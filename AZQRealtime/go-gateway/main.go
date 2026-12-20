package main

import (
	"bytes"
	"context"
	"crypto/hmac"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"html"
	"io"
	"log"
	"math"
	"math/rand"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"

	"azq-go-gateway/internal/hub"
	"azq-go-gateway/internal/store"

	"github.com/gorilla/websocket"
)

type Candle struct {
	Time   int64   `json:"time"`
	Open   float64 `json:"open"`
	High   float64 `json:"high"`
	Low    float64 `json:"low"`
	Close  float64 `json:"close"`
	Volume float64 `json:"volume"`
}

type cachedSeries struct {
	candles   []Candle
	source    string
	fetchedAt time.Time
}

type Gateway struct {
	hub          *hub.Hub
	store        *store.Store
	rustURL      string
	duckURL      string
	uiDir        string
	opentickUI     string
	universePath   string
	indicatorsPath string
	upgrader       websocket.Upgrader
	httpClient   *http.Client

	cacheMu     sync.RWMutex
	candleCache map[string]cachedSeries
}

func newGateway() *Gateway {
	rustURL := getenv("RUST_ENGINE_URL", "http://127.0.0.1:8090")
	duckURL := getenv("DUCKDB_WORKER_URL", "http://127.0.0.1:8095")
	redisAddr := getenv("REDIS_ADDR", "")
	pgDSN := getenv("TIMESCALE_DSN", "")
	uiDir := getenv("UI_DIR", "/app/ui")
	opentickUI := getenv("OPENTICK_UI", "/app/opentick/crates/server/src/assets/terminal.html")
	universePath := getenv("UNIVERSE_PATH", "/app/universe/screener_universe.json")
	indicatorsPath := getenv("INDICATORS_PATH", "/app/data/indicators.json")

	return &Gateway{
		hub:            hub.New(),
		store:          store.New(redisAddr, pgDSN),
		rustURL:        rustURL,
		duckURL:        duckURL,
		uiDir:          uiDir,
		opentickUI:     opentickUI,
		universePath:   universePath,
		indicatorsPath: indicatorsPath,
		candleCache:  make(map[string]cachedSeries),
		httpClient:   &http.Client{Timeout: 6 * time.Second},
		upgrader: websocket.Upgrader{
			CheckOrigin: func(r *http.Request) bool { return true },
		},
	}
}

func getenv(k, def string) string {
	if v := strings.TrimSpace(os.Getenv(k)); v != "" {
		return v
	}
	return def
}

func mapYahooSymbol(symbol, market string) string {
	s := strings.ToUpper(strings.TrimSpace(symbol))
	switch s {
	case "BANKNIFTY", "NIFTY BANK":
		return "^NSEBANK"
	case "NIFTY", "NIFTY 50":
		return "^NSEI"
	case "SENSEX":
		return "^BSESN"
	case "INDIAVIX":
		return "^INDIAVIX"
	case "CNX500":
		return "^CRSLDX"
	case "CNXIT":
		return "^CNXIT"
	case "CNXAUTO":
		return "^CNXAUTO"
	case "CNXFINANCE":
		return "^CNXFIN"
	case "CNXPHARMA":
		return "^CNXPHARMA"
	case "CNXMETAL":
		return "^CNXMETAL"
	case "CNXFMCG":
		return "^CNXFMCG"
	case "CNXREALTY":
		return "^CNXREALTY"
	case "CNXENERGY":
		return "^CNXENERGY"
	case "CNXPSUBANK":
		return "^CNXPSUBANK"
	case "CNXMEDIA":
		return "^CNXMEDIA"
	case "CNXMNC":
		return "^CNXMNC"
	case "CNXINFRA":
		return "^CNXINFRA"
	case "FINNIFTY":
		return "NIFTY_FIN_SERVICE.NS"
	case "SPX", "GSPC":
		return "^GSPC"
	case "NDX", "IXIC":
		return "^NDX"
	case "DJI", "DOW":
		return "^DJI"
	case "RUT":
		return "^RUT"
	case "VIX":
		return "^VIX"
	}
	if strings.HasPrefix(s, "^") || strings.Contains(s, ".") {
		return s
	}
	if strings.EqualFold(market, "US") {
		return s
	}
	return s + ".NS"
}

func yahooIntervalRange(tf string) (string, string) {
	switch tf {
	case "1m":
		return "1m", "5d"
	case "5m":
		return "5m", "1mo"
	case "15m":
		return "15m", "1mo"
	case "1h":
		return "60m", "3mo"
	case "1d":
		return "1d", "2y"
	case "1w":
		return "1wk", "5y"
	default:
		return "5m", "1mo"
	}
}

func (g *Gateway) fetchYahooCandles(symbol, market, tf string, bars int) ([]Candle, error) {
	ySym := mapYahooSymbol(symbol, market)
	interval, rng := yahooIntervalRange(tf)
	url := "https://query1.finance.yahoo.com/v8/finance/chart/" + ySym + "?interval=" + interval + "&range=" + rng
	req, err := http.NewRequest(http.MethodGet, url, nil)
	if err != nil {
		return nil, err
	}
	req.Header.Set("User-Agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64)")
	resp, err := g.httpClient.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return nil, io.EOF
	}
	var payload struct {
		Chart struct {
			Result []struct {
				Timestamp  []int64 `json:"timestamp"`
				Indicators struct {
					Quote []struct {
						Open   []*float64 `json:"open"`
						High   []*float64 `json:"high"`
						Low    []*float64 `json:"low"`
						Close  []*float64 `json:"close"`
						Volume []*float64 `json:"volume"`
					} `json:"quote"`
				} `json:"indicators"`
			} `json:"result"`
		} `json:"chart"`
	}
	if err := json.NewDecoder(resp.Body).Decode(&payload); err != nil {
		return nil, err
	}
	if len(payload.Chart.Result) == 0 || len(payload.Chart.Result[0].Indicators.Quote) == 0 {
		return nil, io.EOF
	}
	res := payload.Chart.Result[0]
	q := res.Indicators.Quote[0]
	out := make([]Candle, 0, len(res.Timestamp))
	for i, ts := range res.Timestamp {
		if i >= len(q.Open) || i >= len(q.High) || i >= len(q.Low) || i >= len(q.Close) {
			break
		}
		if q.Open[i] == nil || q.High[i] == nil || q.Low[i] == nil || q.Close[i] == nil {
			continue
		}
		vol := 0.0
		if i < len(q.Volume) && q.Volume[i] != nil {
			vol = *q.Volume[i]
		}
		out = append(out, Candle{
			Time:   ts,
			Open:   round2(*q.Open[i]),
			High:   round2(*q.High[i]),
			Low:    round2(*q.Low[i]),
			Close:  round2(*q.Close[i]),
			Volume: vol,
		})
	}
	if len(out) < 20 {
		return nil, io.EOF
	}
	if len(out) > bars {
		out = out[len(out)-bars:]
	}
	return out, nil
}

func (g *Gateway) getCandlesWithSource(symbol, market, tf string, bars int) ([]Candle, string) {
	key := symbol + ":" + market + ":" + tf
	ttl := 45 * time.Second
	if tf == "1d" || tf == "1w" {
		ttl = 180 * time.Second
	}
	g.cacheMu.RLock()
	cached, ok := g.candleCache[key]
	g.cacheMu.RUnlock()
	if ok && len(cached.candles) >= 20 && time.Since(cached.fetchedAt) < ttl {
		n := len(cached.candles)
		if n > bars {
			return cached.candles[n-bars:], cached.source
		}
		return cached.candles, cached.source
	}

	if live, err := g.fetchYahooCandles(symbol, market, tf, bars); err == nil && len(live) >= 20 {
		g.cacheMu.Lock()
		g.candleCache[key] = cachedSeries{candles: live, source: "yahoo_finance_live", fetchedAt: time.Now()}
		g.cacheMu.Unlock()
		return live, "yahoo_finance_live"
	}

	// Deterministic fallback only if upstream is offline
	step := int64(300)
	switch tf {
	case "1m":
		step = 60
	case "15m":
		step = 900
	case "1h":
		step = 3600
	case "1d":
		step = 86400
	case "1w":
		step = 604800
	}
	base := 63800.0
	if strings.Contains(symbol, "NIFTY") && !strings.Contains(symbol, "BANK") {
		base = 24200.0
	} else if symbol == "RELIANCE" {
		base = 1280.0
	} else if symbol == "ITC" {
		base = 470.0
	}

	rng := rand.New(rand.NewSource(int64(len(symbol)*131 + len(tf)*17)))
	now := time.Now().Unix()
	out := make([]Candle, 0, bars)
	px := base
	for i := 0; i < bars; i++ {
		o := px
		wave := math.Sin(float64(i)*0.22) * (base * 0.0025)
		px = math.Max(10.0, o+wave+(rng.Float64()-0.48)*base*0.003)
		hi := math.Max(o, px) + rng.Float64()*base*0.0018
		lo := math.Min(o, px) - rng.Float64()*base*0.0018
		out = append(out, Candle{
			Time:   now - int64(bars-i)*step,
			Open:   round2(o),
			High:   round2(hi),
			Low:    round2(lo),
			Close:  round2(px),
			Volume: float64(25000 + rng.Intn(95000)),
		})
	}
	g.cacheMu.Lock()
	g.candleCache[key] = cachedSeries{candles: out, source: "fallback_seed", fetchedAt: time.Now()}
	g.cacheMu.Unlock()
	return out, "fallback_seed"
}

func (g *Gateway) getCandlesByMode(symbol, market, tf string, bars int, mode string) ([]Candle, string) {
	if strings.EqualFold(mode, "offline") {
		rows, src := g.store.LoadCandlesFromDB(context.Background(), symbol, tf, bars)
		if len(rows) >= 20 {
			out := make([]Candle, len(rows))
			for i, r := range rows {
				out[i] = Candle{Time: r.Time, Open: r.Open, High: r.High, Low: r.Low, Close: r.Close, Volume: r.Volume}
			}
			return out, src
		}
		key := symbol + ":" + market + ":" + tf
		g.cacheMu.RLock()
		cached, ok := g.candleCache[key]
		g.cacheMu.RUnlock()
		if ok && len(cached.candles) >= 20 {
			return cached.candles, "memory_offline_cache"
		}
		return []Candle{}, "offline_db_empty"
	}

	cs, src := g.getCandlesWithSource(symbol, market, tf, bars)
	if src == "yahoo_finance_live" && len(cs) >= 20 {
		rows := make([]store.CandleRow, len(cs))
		for i, c := range cs {
			rows[i] = store.CandleRow{Time: c.Time, Open: c.Open, High: c.High, Low: c.Low, Close: c.Close, Volume: c.Volume}
		}
		go g.store.SaveCandles(context.Background(), symbol, tf, rows)
	}
	return cs, src
}

func (g *Gateway) getCandles(symbol, tf string, bars int) []Candle {
	c, _ := g.getCandlesWithSource(symbol, "IN", tf, bars)
	return c
}

func round2(v float64) float64 {
	return math.Round(v*100) / 100
}

func (g *Gateway) handleHealth(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, map[string]any{
		"status":   "ok",
		"service":  "azq-go-gateway",
		"backends": g.store.BackendStatus(),
	})
}

func tfScope(tf string) string {
	t := strings.ToUpper(strings.TrimSpace(tf))
	if t == "1M" || t == "3M" || t == "5M" || t == "15M" || strings.HasPrefix(t, "INTRADAY") {
		return "INTRADAY"
	}
	if t == "1W" || t == "WEEKLY" {
		return "WEEKLY"
	}
	if t == "1MO" || t == "MONTHLY" {
		return "MONTHLY"
	}
	return "DAILY"
}

func (g *Gateway) handleIndicators(w http.ResponseWriter, r *http.Request) {
	tf := r.URL.Query().Get("tf")
	scope := tfScope(tf)
	raw, err := os.ReadFile(g.indicatorsPath)
	if err != nil {
		writeJSON(w, http.StatusOK, map[string]any{"scope": scope, "indicators": []any{}, "active": nil})
		return
	}
	var all []map[string]any
	_ = json.Unmarshal(raw, &all)
	var matched []map[string]any
	var active map[string]any
	for _, item := range all {
		sc := strings.ToUpper(fmt.Sprintf("%v", item["timeframe_scope"]))
		if tf == "" || sc == scope || sc == "ALL" {
			matched = append(matched, item)
			if active == nil && sc == scope {
				active = item
			}
		}
	}
	if active == nil && len(matched) > 0 {
		active = matched[0]
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"scope":      scope,
		"indicators": all,
		"matched":    matched,
		"active":     active,
	})
}

func (g *Gateway) handleIndicatorsSave(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
		return
	}
	var req struct {
		ID             string `json:"id"`
		Name           string `json:"name"`
		TimeframeScope string `json:"timeframe_scope"`
		Code           string `json:"code"`
		Note           string `json:"note"`
	}
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		http.Error(w, "invalid json", http.StatusBadRequest)
		return
	}
	if strings.TrimSpace(req.ID) == "" {
		req.ID = strings.ToLower(strings.ReplaceAll(strings.TrimSpace(req.Name), " ", "_"))
	}
	if req.TimeframeScope == "" {
		req.TimeframeScope = "ALL"
	}
	raw, _ := os.ReadFile(g.indicatorsPath)
	var all []map[string]any
	_ = json.Unmarshal(raw, &all)
	now := time.Now().Format("2006-01-02 15:04:05 IST")
	var updated map[string]any
	for i, item := range all {
		if fmt.Sprintf("%v", item["id"]) == req.ID {
			ver := fmt.Sprintf("%v", item["version"])
			parts := strings.Split(ver, ".")
			newVer := "1.0.1"
			if len(parts) == 3 {
				var patch int
				_, _ = fmt.Sscanf(parts[2], "%d", &patch)
				newVer = fmt.Sprintf("%s.%s.%d", parts[0], parts[1], patch+1)
			}
			hist, _ := item["history"].([]any)
			hist = append(hist, map[string]any{"version": ver, "updated_at": item["updated_at"], "note": req.Note, "code": item["code"]})
			if req.Name != "" {
				item["name"] = req.Name
			}
			item["timeframe_scope"] = strings.ToUpper(req.TimeframeScope)
			if req.Code != "" {
				item["code"] = req.Code
			}
			item["version"] = newVer
			item["updated_at"] = now
			item["history"] = hist
			all[i] = item
			updated = item
			break
		}
	}
	if updated == nil {
		updated = map[string]any{
			"id": req.ID, "name": req.Name, "timeframe_scope": strings.ToUpper(req.TimeframeScope),
			"version": "1.0.0", "updated_at": now, "enabled": true, "code": req.Code, "history": []any{},
		}
		all = append(all, updated)
	}
	b, _ := json.MarshalIndent(all, "", "  ")
	_ = os.WriteFile(g.indicatorsPath, b, 0644)
	writeJSON(w, http.StatusOK, map[string]any{"status": "ok", "indicator": updated})
}

func (g *Gateway) handleSymbols(w http.ResponseWriter, r *http.Request) {
	raw, err := os.ReadFile(g.universePath)
	if err != nil {
		writeJSON(w, http.StatusOK, map[string]any{
			"indices":    []map[string]string{{"name": "Nifty Bank", "tv": "BANKNIFTY"}, {"name": "Nifty 50", "tv": "NIFTY"}},
			"stocks":     []map[string]string{{"name": "Reliance Industries", "ticker": "RELIANCE"}, {"name": "ITC", "ticker": "ITC"}, {"name": "TCS", "ticker": "TCS"}},
			"us_indices": []map[string]string{{"name": "S&P 500", "tv": "^GSPC"}, {"name": "Nasdaq 100", "tv": "^NDX"}},
			"us_stocks":  []map[string]string{{"name": "Apple", "ticker": "AAPL"}, {"name": "NVIDIA", "ticker": "NVDA"}},
			"source":     "fallback",
		})
		return
	}
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(http.StatusOK)
	_, _ = w.Write(raw)
}

func (g *Gateway) handleCandles(w http.ResponseWriter, r *http.Request) {
	sym := strings.ToUpper(strings.TrimSpace(r.URL.Query().Get("symbol")))
	if sym == "" {
		sym = "BANKNIFTY"
	}
	market := strings.ToUpper(strings.TrimSpace(r.URL.Query().Get("market")))
	if market == "" {
		market = "IN"
	}
	tf := strings.TrimSpace(r.URL.Query().Get("tf"))
	if tf == "" {
		tf = "5m"
	}
	mode := strings.TrimSpace(r.URL.Query().Get("mode"))
	candles, source := g.getCandlesByMode(sym, market, tf, 150, mode)
	writeJSON(w, http.StatusOK, map[string]any{
		"symbol":  sym,
		"market":  market,
		"tf":      tf,
		"mode":    mode,
		"source":  source,
		"candles": candles,
	})
}

func (g *Gateway) handleAnalyze(w http.ResponseWriter, r *http.Request) {
	sym := strings.ToUpper(strings.TrimSpace(r.URL.Query().Get("symbol")))
	if sym == "" {
		sym = "BANKNIFTY"
	}
	market := strings.ToUpper(strings.TrimSpace(r.URL.Query().Get("market")))
	if market == "" {
		market = "IN"
	}
	tf := strings.TrimSpace(r.URL.Query().Get("tf"))
	if tf == "" {
		tf = "5m"
	}
	mode := strings.TrimSpace(r.URL.Query().Get("mode"))
	candles, source := g.getCandlesByMode(sym, market, tf, 150, mode)
	if len(candles) == 0 {
		writeJSON(w, http.StatusOK, map[string]any{
			"symbol": sym, "market": market, "tf": tf, "mode": mode, "source": source,
			"candles": []Candle{}, "patterns": []any{}, "error": "No offline DB candles stored yet for this symbol/tf. Switch to Online once to populate TimescaleDB.",
		})
		return
	}
	body, _ := json.Marshal(map[string]any{"candles": candles})
	resp, err := http.Post(g.rustURL+"/analyze", "application/json", bytes.NewReader(body))
	if err != nil {
		writeJSON(w, http.StatusBadGateway, map[string]string{"error": "rust-engine unavailable: " + err.Error()})
		return
	}
	defer resp.Body.Close()
	raw, _ := io.ReadAll(resp.Body)
	var analysis map[string]any
	_ = json.Unmarshal(raw, &analysis)
	analysis["symbol"] = sym
	analysis["market"] = market
	analysis["tf"] = tf
	analysis["source"] = source
	analysis["candles"] = candles
	writeJSON(w, http.StatusOK, analysis)
}

func (g *Gateway) fetchWalkForward(r *http.Request) (string, string, string, string, map[string]any, error) {
	sym := strings.ToUpper(strings.TrimSpace(r.URL.Query().Get("symbol")))
	if sym == "" {
		sym = "BANKNIFTY"
	}
	market := strings.ToUpper(strings.TrimSpace(r.URL.Query().Get("market")))
	if market == "" {
		market = "IN"
	}
	tf := strings.TrimSpace(r.URL.Query().Get("tf"))
	if tf == "" {
		tf = "5m"
	}
	mode := strings.TrimSpace(r.URL.Query().Get("mode"))
	candles, source := g.getCandlesByMode(sym, market, tf, 150, mode)
	body, _ := json.Marshal(map[string]any{"candles": candles})
	resp, err := http.Post(g.rustURL+"/walkforward", "application/json", bytes.NewReader(body))
	if err != nil {
		return sym, market, tf, source, nil, err
	}
	defer resp.Body.Close()
	raw, _ := io.ReadAll(resp.Body)
	var wf map[string]any
	if err := json.Unmarshal(raw, &wf); err != nil {
		return sym, market, tf, source, nil, err
	}
	wf["symbol"] = sym
	wf["market"] = market
	wf["tf"] = tf
	wf["source"] = source
	return sym, market, tf, source, wf, nil
}

func (g *Gateway) handleWalkForward(w http.ResponseWriter, r *http.Request) {
	_, _, _, _, wf, err := g.fetchWalkForward(r)
	if err != nil {
		writeJSON(w, http.StatusBadGateway, map[string]string{"error": "rust-engine unavailable: " + err.Error()})
		return
	}
	writeJSON(w, http.StatusOK, wf)
}

func (g *Gateway) handleWalkForwardHTML(w http.ResponseWriter, r *http.Request) {
	sym, market, tf, source, wf, err := g.fetchWalkForward(r)
	if err != nil {
		http.Error(w, "rust-engine unavailable: "+err.Error(), http.StatusBadGateway)
		return
	}
	up, _ := wf["upcoming_suggestion"].(map[string]any)
	trades, _ := wf["trades"].([]any)
	var rows strings.Builder
	for _, item := range trades {
		tr, _ := item.(map[string]any)
		outc := fmt.Sprintf("%v", tr["outcome"])
		clr := "#94a3b8"
		switch outc {
		case "SUCCEEDED":
			clr = "#10b981"
		case "FAKE_BREAKOUT_RECOVERED":
			clr = "#f59e0b"
		case "FAILED":
			clr = "#ef4444"
		}
		rows.WriteString(fmt.Sprintf(
			"<tr><td>%v</td><td>%s</td><td>%s</td><td>%v</td><td>%v</td><td>%v</td><td style='color:%s;font-weight:700;'>%s</td><td>%v</td><td>%v%%</td></tr>",
			tr["id"], html.EscapeString(fmt.Sprintf("%v", tr["pattern_name"])), html.EscapeString(fmt.Sprintf("%v", tr["bias"])),
			tr["entry_price"], tr["target_price"], tr["stop_loss"], clr, html.EscapeString(outc), tr["bars_to_outcome"], tr["pnl_pct"],
		))
	}
	page := fmt.Sprintf(`<!DOCTYPE html><html><head><meta charset="utf-8"><title>AZQ Walk-Forward Report — %s (%s)</title>
<style>body{font-family:Inter,Segoe UI,sans-serif;background:#070b12;color:#e2e8f0;padding:24px;}
.card{background:#0f172a;border:1px solid #1e293b;border-radius:10px;padding:16px;margin-bottom:16px;}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;}
table{width:100%%;border-collapse:collapse;font-size:12px;}th,td{border-bottom:1px solid #1e293b;padding:7px 8px;text-align:left;}th{color:#38bdf8;}
@media print{body{background:#fff;color:#000;}.card{border-color:#ccc;background:#fff;}}</style></head><body>
<h2>AZQ Zero-Lookahead Walk-Forward Backtest Report — %s (%s · %s · %s)</h2>
<div class="card grid">
<div><small>Total Signals</small><h3>%v</h3></div>
<div><small>Succeeded</small><h3 style="color:#10b981;">%v</h3></div>
<div><small>Fake Breakout → Target</small><h3 style="color:#f59e0b;">%v</h3></div>
<div><small>Failed</small><h3 style="color:#ef4444;">%v</h3></div>
<div><small>Success Rate</small><h3>%v%%</h3></div>
<div><small>Directional Accuracy</small><h3 style="color:#38bdf8;">%v%%</h3></div>
</div>
<div class="card"><strong>Upcoming Suggestion:</strong> %v — %v | Entry: <b>%v</b> · Target: <b>%v</b> · Stop: <b>%v</b><br><small>%v</small></div>
<div class="card"><table><thead><tr><th>#</th><th>Pattern</th><th>Bias</th><th>Entry</th><th>Target</th><th>Stop</th><th>Outcome</th><th>Bars</th><th>PnL%%</th></tr></thead><tbody>%s</tbody></table></div>
</body></html>`,
		html.EscapeString(sym), html.EscapeString(tf),
		html.EscapeString(sym), html.EscapeString(market), html.EscapeString(tf), html.EscapeString(source),
		wf["total_signals"], wf["succeeded_count"], wf["fake_breakout_recovered_count"], wf["failed_count"],
		wf["success_rate_pct"], wf["directional_accuracy_pct"],
		up["action"], html.EscapeString(fmt.Sprintf("%v", up["pattern_name"])), up["entry_price"], up["target_price"], up["stop_loss"],
		html.EscapeString(fmt.Sprintf("%v", up["rationale"])), rows.String(),
	)
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	w.WriteHeader(http.StatusOK)
	_, _ = w.Write([]byte(page))
}

func pdfEscape(s string) string {
	s = strings.ReplaceAll(s, "\\", "\\\\")
	s = strings.ReplaceAll(s, "(", "\\(")
	s = strings.ReplaceAll(s, ")", "\\)")
	return s
}

func (g *Gateway) handleWalkForwardPDF(w http.ResponseWriter, r *http.Request) {
	sym, market, tf, source, wf, err := g.fetchWalkForward(r)
	if err != nil {
		http.Error(w, "rust-engine unavailable: "+err.Error(), http.StatusBadGateway)
		return
	}
	up, _ := wf["upcoming_suggestion"].(map[string]any)
	trades, _ := wf["trades"].([]any)

	lines := []string{
		fmt.Sprintf("AZQ Zero-Lookahead Walk-Forward Report: %s (%s | %s | %s)", sym, market, tf, source),
		fmt.Sprintf("Total Signals: %v | Succeeded: %v | Fake-Breakout-Recovered: %v | Failed: %v | Open: %v",
			wf["total_signals"], wf["succeeded_count"], wf["fake_breakout_recovered_count"], wf["failed_count"], wf["open_count"]),
		fmt.Sprintf("Success Rate: %v%% | Effective Directional Accuracy: %v%%", wf["success_rate_pct"], wf["directional_accuracy_pct"]),
		fmt.Sprintf("Upcoming Suggestion: %v - %v | Entry: %v | Target: %v | Stop: %v",
			up["action"], up["pattern_name"], up["entry_price"], up["target_price"], up["stop_loss"]),
		"------------------------------------------------------------------------------------------------",
		"#   Pattern                          Bias     Entry      Target     Stop       Outcome                  PnL%",
	}
	for i, item := range trades {
		if i >= 42 {
			lines = append(lines, fmt.Sprintf("... (%d total signals; view report.html for full list)", len(trades)))
			break
		}
		tr, _ := item.(map[string]any)
		lines = append(lines, fmt.Sprintf("%-3v %-32s %-8s %-10v %-10v %-10v %-24s %v%%",
			tr["id"], fmt.Sprintf("%.31s", fmt.Sprintf("%v", tr["pattern_name"])), tr["bias"],
			tr["entry_price"], tr["target_price"], tr["stop_loss"], tr["outcome"], tr["pnl_pct"],
		))
	}

	var stream strings.Builder
	stream.WriteString("BT\n/F1 9 Tf\n36 760 Td\n13 TL\n")
	for idx, ln := range lines {
		if idx == 0 {
			stream.WriteString(fmt.Sprintf("(%s) Tj\n", pdfEscape(ln)))
		} else {
			stream.WriteString(fmt.Sprintf("T* (%s) Tj\n", pdfEscape(ln)))
		}
	}
	stream.WriteString("ET\n")
	content := stream.String()

	objs := []string{
		"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
		"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
		"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n",
		fmt.Sprintf("4 0 obj\n<< /Length %d >>\nstream\n%sendstream\nendobj\n", len(content), content),
		"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>\nendobj\n",
	}
	var pdf bytes.Buffer
	pdf.WriteString("%PDF-1.4\n")
	offsets := make([]int, len(objs))
	for i, o := range objs {
		offsets[i] = pdf.Len()
		pdf.WriteString(o)
	}
	xref := pdf.Len()
	pdf.WriteString(fmt.Sprintf("xref\n0 %d\n0000000000 65535 f \n", len(objs)+1))
	for _, off := range offsets {
		pdf.WriteString(fmt.Sprintf("%010d 00000 n \n", off))
	}
	pdf.WriteString(fmt.Sprintf("trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n", len(objs)+1, xref))

	w.Header().Set("Content-Type", "application/pdf")
	w.Header().Set("Content-Disposition", fmt.Sprintf("inline; filename=\"azq_walkforward_%s_%s.pdf\"", sym, tf))
	w.WriteHeader(http.StatusOK)
	_, _ = w.Write(pdf.Bytes())
}

func (g *Gateway) handleGreeks(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
		return
	}
	rawBody, err := io.ReadAll(r.Body)
	if err != nil {
		http.Error(w, err.Error(), http.StatusBadRequest)
		return
	}
	resp, err := http.Post(g.rustURL+"/greeks", "application/json", bytes.NewReader(rawBody))
	if err != nil {
		writeJSON(w, http.StatusBadGateway, map[string]string{"error": "rust-engine unavailable: " + err.Error()})
		return
	}
	defer resp.Body.Close()
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(resp.StatusCode)
	_, _ = io.Copy(w, resp.Body)
}

func (g *Gateway) handleArchive(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
		return
	}
	rawBody, err := io.ReadAll(r.Body)
	if err != nil {
		http.Error(w, err.Error(), http.StatusBadRequest)
		return
	}
	resp, err := http.Post(g.duckURL+"/archive", "application/json", bytes.NewReader(rawBody))
	if err != nil {
		writeJSON(w, http.StatusBadGateway, map[string]string{"error": "duckdb-worker unavailable: " + err.Error()})
		return
	}
	defer resp.Body.Close()
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(resp.StatusCode)
	_, _ = io.Copy(w, resp.Body)
}

func (g *Gateway) handleIngest(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
		return
	}
	var ev store.TickEvent
	if err := json.NewDecoder(r.Body).Decode(&ev); err != nil {
		http.Error(w, "invalid json", http.StatusBadRequest)
		return
	}
	if ev.Symbol == "" {
		ev.Symbol = "BANKNIFTY"
	}
	if ev.Time == 0 {
		ev.Time = time.Now().Unix()
	}
	if err := g.store.SaveTickSaga(r.Context(), ev); err != nil {
		http.Error(w, err.Error(), http.StatusInternalServerError)
		return
	}
	payload, _ := json.Marshal(ev)
	sent := g.hub.Broadcast(strings.ToUpper(ev.Symbol), payload)
	writeJSON(w, http.StatusOK, map[string]any{"status": "ok", "broadcasted": sent})
}

func (g *Gateway) handleWS(w http.ResponseWriter, r *http.Request) {
	sym := strings.ToUpper(strings.TrimPrefix(r.URL.Path, "/ws/ticks/"))
	if sym == "" {
		sym = "BANKNIFTY"
	}
	conn, err := g.upgrader.Upgrade(w, r, nil)
	if err != nil {
		return
	}
	g.hub.Subscribe(sym, conn)
	defer func() {
		g.hub.Unsubscribe(sym, conn)
		_ = conn.Close()
	}()

	// Stream real-time ticks + PE-CE diff every 1s
	ticker := time.NewTicker(1 * time.Second)
	defer ticker.Stop()
	candles := g.getCandles(sym, "5m", 120)
	px := candles[len(candles)-1].Close
	peOi := int64(5040000)
	ceOi := int64(7270000)

	for {
		select {
		case <-ticker.C:
			px = round2(px + (rand.Float64()-0.49)*14.0)
			peOi += int64(rand.Intn(12000) - 4000)
			ceOi += int64(rand.Intn(12000) - 4500)
			ev := store.TickEvent{
				Symbol:   sym,
				Time:     time.Now().Unix(),
				Price:    px,
				Volume:   float64(500 + rand.Intn(2500)),
				PeCeDiff: float64(peOi - ceOi),
				PeOi:     peOi,
				CeOi:     ceOi,
				Source:   "go-ws-hub",
			}
			_ = g.store.SaveTickSaga(context.Background(), ev)
			b, _ := json.Marshal(ev)
			if err := conn.WriteMessage(websocket.TextMessage, b); err != nil {
				return
			}
		}
	}
}

type otInst struct {
	ID        int     `json:"id"`
	Symbol    string  `json:"symbol"`
	Market    string  `json:"market"`
	Tick      float64 `json:"tick"`
	Last      float64 `json:"last"`
	Bid       float64 `json:"bid"`
	Ask       float64 `json:"ask"`
	Change24h float64 `json:"change24h"`
}

func (g *Gateway) otList() []otInst {
	base := []struct {
		sym string
		mkt string
	}{
		{"BANKNIFTY", "IN"}, {"NIFTY", "IN"}, {"SENSEX", "IN"},
		{"RELIANCE", "IN"}, {"TCS", "IN"}, {"HDFCBANK", "IN"},
		{"INFY", "IN"}, {"ICICIBANK", "IN"}, {"SBIN", "IN"}, {"ITC", "IN"},
		{"AAPL", "US"}, {"NVDA", "US"}, {"MSFT", "US"}, {"^GSPC", "US"}, {"^NDX", "US"},
	}
	out := make([]otInst, 0, len(base))
	for idx, b := range base {
		cs, _ := g.getCandlesWithSource(b.sym, b.mkt, "1d", 30)
		last := 100.0
		chg := 0.0
		if len(cs) > 0 {
			last = cs[len(cs)-1].Close
			if len(cs) > 1 && cs[len(cs)-2].Close > 0 {
				chg = round2((last - cs[len(cs)-2].Close) / cs[len(cs)-2].Close * 100.0)
			}
		}
		out = append(out, otInst{
			ID:        idx + 1,
			Symbol:    b.sym,
			Market:    b.mkt,
			Tick:      0.05,
			Last:      last,
			Bid:       round2(last - 0.05),
			Ask:       round2(last + 0.05),
			Change24h: chg,
		})
	}
	return out
}

func (g *Gateway) handleOTHealth(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, map[string]any{"name": "opentick", "server": "azq-go-gateway", "ok": true})
}

func (g *Gateway) handleOTInstruments(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, g.otList())
}

func (g *Gateway) handleOTCandles(w http.ResponseWriter, r *http.Request) {
	idStr := r.URL.Query().Get("symbol")
	tf := strings.TrimSpace(r.URL.Query().Get("tf"))
	if tf == "" {
		tf = "5m"
	}
	sym, mkt := "BANKNIFTY", "IN"
	symID := 1
	for _, it := range g.otList() {
		if strings.EqualFold(it.Symbol, idStr) || strings.TrimSpace(idStr) == strconvItoa(it.ID) {
			sym, mkt, symID = it.Symbol, it.Market, it.ID
			break
		}
	}
	cs, _ := g.getCandlesWithSource(sym, mkt, tf, 150)
	bars := make([]map[string]any, 0, len(cs))
	for _, c := range cs {
		bars = append(bars, map[string]any{"t": c.Time, "o": c.Open, "h": c.High, "l": c.Low, "c": c.Close, "v": c.Volume})
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"ok":       true,
		"symbolId": symID,
		"symbol":   sym,
		"tf":       tf,
		"replay":   map[string]any{"state": "off"},
		"candles":  bars,
	})
}

func (g *Gateway) handleOTDom(w http.ResponseWriter, r *http.Request) {
	idStr := r.URL.Query().Get("symbol")
	px := 64000.0
	for _, it := range g.otList() {
		if strings.EqualFold(it.Symbol, idStr) || strings.TrimSpace(idStr) == strconvItoa(it.ID) {
			px = it.Last
			break
		}
	}
	bids := make([]map[string]any, 0, 12)
	asks := make([]map[string]any, 0, 12)
	cumB, cumA := 0.0, 0.0
	for i := 1; i <= 12; i++ {
		szB := float64(250 + i*75)
		szA := float64(240 + i*80)
		cumB += szB
		cumA += szA
		bids = append(bids, map[string]any{"p": round2(px - float64(i)*0.5), "s": szB, "c": cumB})
		asks = append(asks, map[string]any{"p": round2(px + float64(i)*0.5), "s": szA, "c": cumA})
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"ok":        true,
		"bids":      bids,
		"asks":      asks,
		"spread":    1.0,
		"imbalance": 0.02,
	})
}

func (g *Gateway) handleOTAccount(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, map[string]any{
		"ok":              true,
		"equityMicro":     100000000000,
		"cashMicro":       100000000000,
		"unrealizedMicro": 0,
		"realizedMicro":   0,
		"positions":       []any{},
		"orders":          []any{},
	})
}

func (g *Gateway) handleOTAlerts(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, map[string]any{"ok": true, "alerts": []any{}})
}

func (g *Gateway) handleOTReplay(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, map[string]any{"ok": true, "state": "off"})
}

func (g *Gateway) handleOTStream(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Content-Type", "text/event-stream")
	w.Header().Set("Cache-Control", "no-cache")
	w.Header().Set("Connection", "keep-alive")
	flusher, ok := w.(http.Flusher)
	if !ok {
		return
	}
	ticker := time.NewTicker(2 * time.Second)
	defer ticker.Stop()
	for {
		select {
		case <-r.Context().Done():
			return
		case <-ticker.C:
			b, _ := json.Marshal(map[string]any{"type": "heartbeat", "ts": time.Now().Unix()})
			_, _ = w.Write([]byte("data: " + string(b) + "\n\n"))
			flusher.Flush()
		}
	}
}

func strconvItoa(n int) string {
	if n == 0 {
		return "0"
	}
	var buf [12]byte
	i := len(buf)
	for n > 0 {
		i--
		buf[i] = byte('0' + n%10)
		n /= 10
	}
	return string(buf[i:])
}

func signAdminCookie(secret, expStr string) string {
	mac := hmac.New(sha256.New, []byte(secret))
	mac.Write([]byte(expStr))
	return expStr + "." + hex.EncodeToString(mac.Sum(nil))
}

func (g *Gateway) isAdminAuthorized(r *http.Request) bool {
	secret := strings.TrimSpace(os.Getenv("AZQ_ADMIN_KEY"))
	if secret == "" {
		return true // local dev mode when AZQ_ADMIN_KEY is not enforced
	}
	hdr := strings.TrimSpace(r.Header.Get("X-AZQ-Admin-Key"))
	if hdr != "" && hmac.Equal([]byte(hdr), []byte(secret)) {
		return true
	}
	if ck, err := r.Cookie("azq_admin"); err == nil {
		parts := strings.SplitN(ck.Value, ".", 2)
		if len(parts) == 2 {
			expected := signAdminCookie(secret, parts[0])
			if hmac.Equal([]byte(ck.Value), []byte(expected)) {
				return true
			}
		}
	}
	return false
}

func (g *Gateway) handleAdminUnlock(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
		return
	}
	secret := strings.TrimSpace(os.Getenv("AZQ_ADMIN_KEY"))
	var req struct {
		Key string `json:"key"`
	}
	_ = json.NewDecoder(r.Body).Decode(&req)
	if secret != "" && !hmac.Equal([]byte(strings.TrimSpace(req.Key)), []byte(secret)) {
		writeJSON(w, http.StatusForbidden, map[string]string{"error": "invalid admin key"})
		return
	}
	if secret != "" {
		exp := fmt.Sprintf("%d", time.Now().Add(4*time.Hour).Unix())
		http.SetCookie(w, &http.Cookie{
			Name:     "azq_admin",
			Value:    signAdminCookie(secret, exp),
			Path:     "/",
			HttpOnly: true,
			SameSite: http.SameSiteStrictMode,
			MaxAge:   14400,
		})
	}
	writeJSON(w, http.StatusOK, map[string]any{"status": "unlocked"})
}

func (g *Gateway) handleAdminDBOverview(w http.ResponseWriter, r *http.Request) {
	if !g.isAdminAuthorized(r) {
		writeJSON(w, http.StatusForbidden, map[string]string{"error": "admin authorization required"})
		return
	}
	ov := g.store.AdminDBOverview(r.Context())
	ov["native_interfaces"] = map[string]string{
		"prometheus_ui":   "http://127.0.0.1:9090/",
		"timescaledb_dsn": "postgres://azq:azq_realtime_secret@127.0.0.1:5432/azq_market",
		"redis_addr":      "127.0.0.1:6379",
		"duckdb_worker":   "http://127.0.0.1:8095/health",
		"parquet_dir":     "AZQRealtime/parquet/",
	}
	writeJSON(w, http.StatusOK, ov)
}

func (g *Gateway) routes() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("/health", g.handleHealth)
	mux.HandleFunc("/api/v1/admin/unlock", g.handleAdminUnlock)
	mux.HandleFunc("/api/v1/admin/db/overview", g.handleAdminDBOverview)
	mux.HandleFunc("/api/health", g.handleOTHealth)
	mux.HandleFunc("/api/instruments", g.handleOTInstruments)
	mux.HandleFunc("/api/candles", g.handleOTCandles)
	mux.HandleFunc("/api/dom", g.handleOTDom)
	mux.HandleFunc("/api/account", g.handleOTAccount)
	mux.HandleFunc("/api/alerts", g.handleOTAlerts)
	mux.HandleFunc("/api/replay", g.handleOTReplay)
	mux.HandleFunc("/api/stream", g.handleOTStream)
	mux.HandleFunc("/api/v1/realtime/symbols", g.handleSymbols)
	mux.HandleFunc("/api/v1/realtime/indicators", g.handleIndicators)
	mux.HandleFunc("/api/v1/realtime/indicators/save", g.handleIndicatorsSave)
	mux.HandleFunc("/api/v1/realtime/candles", g.handleCandles)
	mux.HandleFunc("/api/v1/realtime/analyze", g.handleAnalyze)
	mux.HandleFunc("/api/v1/realtime/walkforward", g.handleWalkForward)
	mux.HandleFunc("/api/v1/realtime/walkforward/report.html", g.handleWalkForwardHTML)
	mux.HandleFunc("/api/v1/realtime/walkforward/report.pdf", g.handleWalkForwardPDF)
	mux.HandleFunc("/api/v1/realtime/greeks", g.handleGreeks)
	mux.HandleFunc("/api/v1/realtime/archive", g.handleArchive)
	mux.HandleFunc("/api/v1/realtime/ingest", g.handleIngest)
	mux.HandleFunc("/ws/ticks/", g.handleWS)
	mux.Handle("/common/", http.StripPrefix("/common/", http.FileServer(http.Dir("/app/common"))))
	mux.HandleFunc("/opentick", func(w http.ResponseWriter, r *http.Request) {
		http.ServeFile(w, r, g.opentickUI)
	})
	mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		http.ServeFile(w, r, filepath.Join(g.uiDir, "pro_terminal.html"))
	})
	return withCORS(mux)
}

func withCORS(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Access-Control-Allow-Origin", "*")
		w.Header().Set("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
		w.Header().Set("Access-Control-Allow-Headers", "Content-Type")
		if r.Method == http.MethodOptions {
			w.WriteHeader(http.StatusNoContent)
			return
		}
		next.ServeHTTP(w, r)
	})
}

func writeJSON(w http.ResponseWriter, code int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(code)
	_ = json.NewEncoder(w).Encode(v)
}

func main() {
	gw := newGateway()
	addr := getenv("LISTEN_ADDR", ":8080")
	log.Printf("AZQ Go Market Gateway listening on %s", addr)
	log.Fatal(http.ListenAndServe(addr, gw.routes()))
}
