package hub

import (
	"sync"

	"github.com/gorilla/websocket"
)

// Hub manages WebSocket subscribers per symbol for zero-duplicate fanout.
type Hub struct {
	mu      sync.RWMutex
	clients map[string]map[*websocket.Conn]struct{}
}

func New() *Hub {
	return &Hub{
		clients: make(map[string]map[*websocket.Conn]struct{}),
	}
}

func (h *Hub) Subscribe(symbol string, conn *websocket.Conn) {
	h.mu.Lock()
	defer h.mu.Unlock()
	if h.clients[symbol] == nil {
		h.clients[symbol] = make(map[*websocket.Conn]struct{})
	}
	h.clients[symbol][conn] = struct{}{}
}

func (h *Hub) Unsubscribe(symbol string, conn *websocket.Conn) {
	h.mu.Lock()
	defer h.mu.Unlock()
	if m, ok := h.clients[symbol]; ok {
		delete(m, conn)
		if len(m) == 0 {
			delete(h.clients, symbol)
		}
	}
}

func (h *Hub) Broadcast(symbol string, payload []byte) int {
	h.mu.RLock()
	conns := make([]*websocket.Conn, 0, len(h.clients[symbol]))
	for c := range h.clients[symbol] {
		conns = append(conns, c)
	}
	h.mu.RUnlock()

	sent := 0
	for _, c := range conns {
		if err := c.WriteMessage(websocket.TextMessage, payload); err != nil {
			h.Unsubscribe(symbol, c)
			_ = c.Close()
		} else {
			sent++
		}
	}
	return sent
}

func (h *Hub) SubscriberCount(symbol string) int {
	h.mu.RLock()
	defer h.mu.RUnlock()
	return len(h.clients[symbol])
}
