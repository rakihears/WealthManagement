package main

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
)

func TestHealthAndCandles(t *testing.T) {
	gw := newGateway()
	srv := httptest.NewServer(gw.routes())
	defer srv.Close()

	res, err := http.Get(srv.URL + "/health")
	if err != nil || res.StatusCode != 200 {
		t.Fatalf("health failed: %v", err)
	}

	cRes, err := http.Get(srv.URL + "/api/v1/realtime/candles?symbol=BANKNIFTY&tf=5m")
	if err != nil || cRes.StatusCode != 200 {
		t.Fatalf("candles failed: %v", err)
	}
	var payload map[string]any
	_ = json.NewDecoder(cRes.Body).Decode(&payload)
	if payload["symbol"] != "BANKNIFTY" {
		t.Fatalf("unexpected symbol: %v", payload["symbol"])
	}
}

func TestIngestSaga(t *testing.T) {
	gw := newGateway()
	srv := httptest.NewServer(gw.routes())
	defer srv.Close()

	body, _ := json.Marshal(map[string]any{
		"symbol": "NIFTY", "price": 24350.5, "volume": 1200, "pe_ce_diff": -150000,
	})
	res, err := http.Post(srv.URL+"/api/v1/realtime/ingest", "application/json", bytes.NewReader(body))
	if err != nil || res.StatusCode != 200 {
		t.Fatalf("ingest failed: %v", err)
	}
}
