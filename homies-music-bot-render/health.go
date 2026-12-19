package main

import (
	"log/slog"
	"net/http"
	"os"
	"time"
)

// startHealthServer opens a tiny HTTP server so web hosts such as Render
// (which require a listening $PORT) accept the service. It only starts when
// the PORT environment variable is set, so normal VPS use is unchanged.
func startHealthServer() {
	port := os.Getenv("PORT")
	if port == "" {
		return
	}

	mux := http.NewServeMux()
	handler := func(w http.ResponseWriter, _ *http.Request) {
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte("Music Bot is running"))
	}
	mux.HandleFunc("/", handler)
	mux.HandleFunc("/health", handler)

	go func() {
		if err := http.ListenAndServe("0.0.0.0:"+port, mux); err != nil {
			slog.Error("health server stopped", "error", err)
		}
	}()

	// Optional keep-alive: Render exposes the public URL as RENDER_EXTERNAL_URL.
	// Pinging it regularly stops free instances from idling out.
	if url := os.Getenv("RENDER_EXTERNAL_URL"); url != "" {
		go func() {
			client := &http.Client{Timeout: 10 * time.Second}
			ticker := time.NewTicker(10 * time.Minute)
			defer ticker.Stop()
			for range ticker.C {
				if resp, err := client.Get(url + "/health"); err == nil {
					_ = resp.Body.Close()
				}
			}
		}()
	}
}
