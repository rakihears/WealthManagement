package store

import (
	"context"
	"encoding/json"
	"sync"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"
	"github.com/redis/go-redis/v9"
)

type TickEvent struct {
	Symbol    string  `json:"symbol"`
	Time      int64   `json:"time"`
	Price     float64 `json:"price"`
	Volume    float64 `json:"volume"`
	PeCeDiff  float64 `json:"pe_ce_diff"`
	PeOi      int64   `json:"pe_oi"`
	CeOi      int64   `json:"ce_oi"`
	Source    string  `json:"source"`
}

// Store provides Redis hot cache + TimescaleDB durable persistence with Saga & in-memory fallback.
type Store struct {
	rdb      *redis.Client
	pg       *pgxpool.Pool
	mu       sync.RWMutex
	memCache map[string]TickEvent
	breaker  map[string]time.Time
}

func New(redisAddr, pgDSN string) *Store {
	s := &Store{
		memCache: make(map[string]TickEvent),
		breaker:  make(map[string]time.Time),
	}
	if redisAddr != "" {
		rdb := redis.NewClient(&redis.Options{Addr: redisAddr, DialTimeout: 2 * time.Second})
		ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
		if err := rdb.Ping(ctx).Err(); err == nil {
			s.rdb = rdb
		}
		cancel()
	}
	if pgDSN != "" {
		ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
		if pool, err := pgxpool.New(ctx, pgDSN); err == nil {
			if err := pool.Ping(ctx); err == nil {
				s.pg = pool
				_, _ = pool.Exec(ctx, `
					CREATE TABLE IF NOT EXISTS azq_rt_ticks (
						symbol TEXT NOT NULL,
						ts TIMESTAMPTZ NOT NULL,
						price DOUBLE PRECISION NOT NULL,
						volume DOUBLE PRECISION NOT NULL,
						pe_ce_diff DOUBLE PRECISION DEFAULT 0,
						PRIMARY KEY (symbol, ts)
					);
					CREATE TABLE IF NOT EXISTS azq_rt_candles (
						symbol TEXT NOT NULL,
						tf TEXT NOT NULL,
						ts BIGINT NOT NULL,
						open DOUBLE PRECISION NOT NULL,
						high DOUBLE PRECISION NOT NULL,
						low DOUBLE PRECISION NOT NULL,
						close DOUBLE PRECISION NOT NULL,
						volume DOUBLE PRECISION NOT NULL,
						PRIMARY KEY (symbol, tf, ts)
					);
				`)
			}
		}
		cancel()
	}
	return s
}

func (s *Store) IsBreakerOpen(key string) bool {
	s.mu.RLock()
	defer s.mu.RUnlock()
	until, ok := s.breaker[key]
	return ok && time.Now().Before(until)
}

func (s *Store) TripBreaker(key string, dur time.Duration) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.breaker[key] = time.Now().Add(dur)
}

// SaveTickSaga executes Redis hot cache + TimescaleDB durable write with compensating rollback on DB failure.
func (s *Store) SaveTickSaga(ctx context.Context, ev TickEvent) error {
	s.mu.Lock()
	prev, hadPrev := s.memCache[ev.Symbol]
	s.memCache[ev.Symbol] = ev
	s.mu.Unlock()

	if s.rdb != nil {
		b, _ := json.Marshal(ev)
		_ = s.rdb.Set(ctx, "azq:tick:"+ev.Symbol, string(b), 5*time.Minute).Err()
	}
	if s.pg != nil {
		_, err := s.pg.Exec(
			ctx,
			`INSERT INTO azq_rt_ticks(symbol, ts, price, volume, pe_ce_diff)
			 VALUES ($1, to_timestamp($2), $3, $4, $5)
			 ON CONFLICT (symbol, ts) DO UPDATE SET price=EXCLUDED.price, volume=EXCLUDED.volume, pe_ce_diff=EXCLUDED.pe_ce_diff`,
			ev.Symbol, ev.Time, ev.Price, ev.Volume, ev.PeCeDiff,
		)
		if err != nil {
			// Compensating rollback in Saga
			s.mu.Lock()
			if hadPrev {
				s.memCache[ev.Symbol] = prev
			} else {
				delete(s.memCache, ev.Symbol)
			}
			s.mu.Unlock()
			return err
		}
	}
	return nil
}

func (s *Store) LatestTick(ctx context.Context, symbol string) (TickEvent, bool) {
	if s.rdb != nil {
		if raw, err := s.rdb.Get(ctx, "azq:tick:"+symbol).Result(); err == nil {
			var ev TickEvent
			if json.Unmarshal([]byte(raw), &ev) == nil {
				return ev, true
			}
		}
	}
	s.mu.RLock()
	defer s.mu.RUnlock()
	ev, ok := s.memCache[symbol]
	return ev, ok
}

func (s *Store) BackendStatus() map[string]bool {
	return map[string]bool{
		"redis_connected":       s.rdb != nil,
		"timescaledb_connected": s.pg != nil,
		"in_memory_fallback":    true,
	}
}

type CandleRow struct {
	Time   int64   `json:"time"`
	Open   float64 `json:"open"`
	High   float64 `json:"high"`
	Low    float64 `json:"low"`
	Close  float64 `json:"close"`
	Volume float64 `json:"volume"`
}

func (s *Store) SaveCandles(ctx context.Context, symbol, tf string, candles []CandleRow) {
	if s.rdb != nil && len(candles) > 0 {
		if b, err := json.Marshal(candles); err == nil {
			_ = s.rdb.Set(ctx, "azq:candles:"+symbol+":"+tf, string(b), 30*time.Minute).Err()
		}
	}
	if s.pg == nil || len(candles) == 0 {
		return
	}
	for _, c := range candles {
		_, _ = s.pg.Exec(ctx, `
			INSERT INTO azq_rt_candles(symbol, tf, ts, open, high, low, close, volume)
			VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
			ON CONFLICT (symbol, tf, ts) DO UPDATE SET
				open = EXCLUDED.open, high = EXCLUDED.high, low = EXCLUDED.low,
				close = EXCLUDED.close, volume = EXCLUDED.volume
		`, symbol, tf, c.Time, c.Open, c.High, c.Low, c.Close, c.Volume)
	}
}

func (s *Store) LoadCandlesFromDB(ctx context.Context, symbol, tf string, limit int) ([]CandleRow, string) {
	if s.pg != nil {
		rows, err := s.pg.Query(ctx, `
			SELECT ts, open, high, low, close, volume
			FROM azq_rt_candles
			WHERE symbol = $1 AND tf = $2
			ORDER BY ts DESC
			LIMIT $3
		`, symbol, tf, limit)
		if err == nil {
			defer rows.Close()
			var desc []CandleRow
			for rows.Next() {
				var c CandleRow
				if rows.Scan(&c.Time, &c.Open, &c.High, &c.Low, &c.Close, &c.Volume) == nil {
					desc = append(desc, c)
				}
			}
			if len(desc) >= 20 {
				// reverse to ascending time order
				for i, j := 0, len(desc)-1; i < j; i, j = i+1, j-1 {
					desc[i], desc[j] = desc[j], desc[i]
				}
				return desc, "timescaledb_offline_db"
			}
		}
	}
	if s.rdb != nil {
		if raw, err := s.rdb.Get(ctx, "azq:candles:"+symbol+":"+tf).Result(); err == nil {
			var cs []CandleRow
			if json.Unmarshal([]byte(raw), &cs) == nil && len(cs) >= 20 {
				return cs, "redis_offline_cache"
			}
		}
	}
	return nil, ""
}

func (s *Store) AdminDBOverview(ctx context.Context) map[string]any {
	out := map[string]any{
		"backends": s.BackendStatus(),
	}
	if s.rdb != nil {
		if dbsize, err := s.rdb.DBSize(ctx).Result(); err == nil {
			out["redis_keys"] = dbsize
		}
	}
	if s.pg != nil {
		var tickCnt, candleCnt int64
		_ = s.pg.QueryRow(ctx, "SELECT COUNT(*) FROM azq_rt_ticks").Scan(&tickCnt)
		_ = s.pg.QueryRow(ctx, "SELECT COUNT(*) FROM azq_rt_candles").Scan(&candleCnt)
		out["timescale_ticks_count"] = tickCnt
		out["timescale_candles_count"] = candleCnt

		rows, err := s.pg.Query(ctx, `
			SELECT symbol, tf, COUNT(*), MAX(ts)
			FROM azq_rt_candles
			GROUP BY symbol, tf
			ORDER BY MAX(ts) DESC
			LIMIT 25
		`)
		if err == nil {
			defer rows.Close()
			var series []map[string]any
			for rows.Next() {
				var sym, tf string
				var cnt, maxTs int64
				if rows.Scan(&sym, &tf, &cnt, &maxTs) == nil {
					series = append(series, map[string]any{"symbol": sym, "tf": tf, "bars": cnt, "last_ts": maxTs})
				}
			}
			out["stored_candle_series"] = series
		}
	}
	return out
}
