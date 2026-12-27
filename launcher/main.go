package main

import (
	"context"
	"crypto/rand"
	"crypto/subtle"
	"encoding/hex"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"mime"
	"net"
	"net/http"
	"os"
	"os/signal"
	"path"
	"path/filepath"
	"strings"
	"sync"
	"syscall"
	"time"
)

type sitePorts struct {
	Portal int `json:"portal"`
	DD     int `json:"dd"`
	BP     int `json:"bp"`
	Map    int `json:"map"`
}

type runtimeConfig struct {
	OfflineLocal  bool   `json:"offlineLocal"`
	PortalPort    int    `json:"portalPort"`
	DDPort        int    `json:"ddPort"`
	BPPort        int    `json:"bpPort"`
	MapPort       int    `json:"mapPort"`
	PortalURL     string `json:"portalUrl"`
	DDURL         string `json:"ddUrl"`
	BPURL         string `json:"bpUrl"`
	MapURL        string `json:"mapUrl"`
	ShutdownURL   string `json:"shutdownUrl"`
	ShutdownToken string `json:"shutdownToken"`
}

func init() {
	_ = mime.AddExtensionType(".wasm", "application/wasm")
	_ = mime.AddExtensionType(".db", "application/octet-stream")
	_ = mime.AddExtensionType(".gz", "application/octet-stream")
	_ = mime.AddExtensionType(".json", "application/json; charset=utf-8")
	_ = mime.AddExtensionType(".js", "application/javascript; charset=utf-8")
	_ = mime.AddExtensionType(".css", "text/css; charset=utf-8")
	_ = mime.AddExtensionType(".svg", "image/svg+xml")
	_ = mime.AddExtensionType(".woff2", "font/woff2")
	_ = mime.AddExtensionType(".woff", "font/woff")
	_ = mime.AddExtensionType(".pdf", "application/pdf")
	_ = mime.AddExtensionType(".png", "image/png")
	_ = mime.AddExtensionType(".html", "text/html; charset=utf-8")
}

func hasAllSiteIndexes(appDir string) bool {
	required := []string{
		filepath.Join(appDir, "portal", "index.html"),
		filepath.Join(appDir, "dd", "index.html"),
		filepath.Join(appDir, "bp", "index.html"),
		filepath.Join(appDir, "map", "index.html"),
	}
	for _, p := range required {
		info, err := os.Stat(p)
		if err != nil || info.IsDir() {
			return false
		}
	}
	return true
}

func findAppDir(override string) (string, bool) {
	if override != "" {
		abs, err := filepath.Abs(override)
		if err == nil && hasAllSiteIndexes(abs) {
			return abs, true
		}
		return abs, false
	}

	exePath, err := os.Executable()
	if err != nil {
		return "", false
	}
	if resolved, rErr := filepath.EvalSymlinks(exePath); rErr == nil {
		exePath = resolved
	}
	exeDir := filepath.Dir(exePath)

	candidates := []string{
		filepath.Join(exeDir, "app"),
		filepath.Clean(filepath.Join(exeDir, "..", "..", "..", "app")),
	}
	for _, c := range candidates {
		if hasAllSiteIndexes(c) {
			return c, true
		}
	}
	if cwd, cErr := os.Getwd(); cErr == nil {
		c := filepath.Join(cwd, "app")
		if hasAllSiteIndexes(c) {
			return c, true
		}
	}
	return candidates[0], false
}

func generateToken() (string, error) {
	buf := make([]byte, 16)
	if _, err := rand.Read(buf); err != nil {
		return "", err
	}
	return hex.EncodeToString(buf), nil
}

func bindListener(host string, preferredPort int) (net.Listener, int, error) {
	if preferredPort > 0 {
		addr := fmt.Sprintf("%s:%d", host, preferredPort)
		if ln, err := net.Listen("tcp", addr); err == nil {
			return ln, ln.Addr().(*net.TCPAddr).Port, nil
		}
	}
	ln, err := net.Listen("tcp", fmt.Sprintf("%s:0", host))
	if err != nil {
		return nil, 0, err
	}
	return ln, ln.Addr().(*net.TCPAddr).Port, nil
}

func isSharedAssetPath(rel string) bool {
	if rel == "sqlite3.js" || rel == "sqlite3.wasm" {
		return true
	}
	for _, prefix := range []string{"fonts/", "icons/", "sources/"} {
		if strings.HasPrefix(rel, prefix) {
			return true
		}
	}
	return false
}

func contentTypeForPath(filePath string) string {
	lower := strings.ToLower(filePath)
	switch {
	case strings.HasSuffix(lower, ".db.gz"), strings.HasSuffix(lower, ".db"), strings.HasSuffix(lower, ".gz"):
		return "application/octet-stream"
	case strings.HasSuffix(lower, ".wasm"):
		return "application/wasm"
	case strings.HasSuffix(lower, ".json"):
		return "application/json; charset=utf-8"
	case strings.HasSuffix(lower, ".js"), strings.HasSuffix(lower, ".mjs"):
		return "application/javascript; charset=utf-8"
	case strings.HasSuffix(lower, ".css"):
		return "text/css; charset=utf-8"
	case strings.HasSuffix(lower, ".html"), strings.HasSuffix(lower, ".htm"):
		return "text/html; charset=utf-8"
	case strings.HasSuffix(lower, ".svg"):
		return "image/svg+xml"
	case strings.HasSuffix(lower, ".woff2"):
		return "font/woff2"
	case strings.HasSuffix(lower, ".woff"):
		return "font/woff"
	case strings.HasSuffix(lower, ".pdf"):
		return "application/pdf"
	case strings.HasSuffix(lower, ".png"):
		return "image/png"
	case strings.HasSuffix(lower, ".jpg"), strings.HasSuffix(lower, ".jpeg"):
		return "image/jpeg"
	case strings.HasSuffix(lower, ".webp"):
		return "image/webp"
	case strings.HasSuffix(lower, ".txt"):
		return "text/plain; charset=utf-8"
	}
	if ct := mime.TypeByExtension(filepath.Ext(lower)); ct != "" {
		return ct
	}
	return "application/octet-stream"
}

func safeJoin(root, rel string) (string, bool) {
	if rel == "" {
		return "", false
	}
	cleanRoot := filepath.Clean(root)
	joined := filepath.Clean(filepath.Join(cleanRoot, filepath.FromSlash(rel)))
	prefix := cleanRoot + string(os.PathSeparator)
	if joined != cleanRoot && !strings.HasPrefix(joined, prefix) {
		return "", false
	}
	return joined, true
}

func extractShutdownToken(r *http.Request) string {
	if tok := strings.TrimSpace(r.Header.Get("X-Offline-Token")); tok != "" {
		return tok
	}
	if tok := strings.TrimSpace(r.URL.Query().Get("token")); tok != "" {
		return tok
	}
	if r.Body != nil {
		body, err := io.ReadAll(io.LimitReader(r.Body, 4096))
		if err == nil && len(body) > 0 {
			var payload struct {
				Token string `json:"token"`
			}
			if json.Unmarshal(body, &payload) == nil {
				return strings.TrimSpace(payload.Token)
			}
		}
	}
	return ""
}

func makeSiteHandler(
	siteName string,
	siteDir string,
	sharedDir string,
	rtCfg runtimeConfig,
	rtJS []byte,
	ports sitePorts,
	allowShutdown bool,
	triggerShutdown func(),
) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		urlPath := r.URL.Path
		if urlPath == "/__offline_runtime.js" {
			w.Header().Set("Content-Type", "application/javascript; charset=utf-8")
			w.Header().Set("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
			w.Header().Set("Access-Control-Allow-Origin", "*")
			w.WriteHeader(http.StatusOK)
			_, _ = w.Write(rtJS)
			return
		}

		if urlPath == "/__health" {
			w.Header().Set("Content-Type", "application/json; charset=utf-8")
			w.Header().Set("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
			w.Header().Set("Access-Control-Allow-Origin", "*")
			_ = json.NewEncoder(w).Encode(map[string]any{
				"status":       "ok",
				"site":         siteName,
				"offlineLocal": true,
				"ports":        ports,
			})
			return
		}

		if allowShutdown && urlPath == "/__shutdown" {
			if r.Method != http.MethodPost {
				http.Error(w, "Method not allowed", http.StatusMethodNotAllowed)
				return
			}
			provided := extractShutdownToken(r)
			if r.Body != nil {
				_, _ = io.Copy(io.Discard, io.LimitReader(r.Body, 4096))
			}
			if len(provided) != len(rtCfg.ShutdownToken) ||
				subtle.ConstantTimeCompare([]byte(provided), []byte(rtCfg.ShutdownToken)) != 1 {
				w.Header().Set("Content-Type", "application/json; charset=utf-8")
				w.WriteHeader(http.StatusForbidden)
				_, _ = w.Write([]byte(`{"error":"invalid shutdown token"}`))
				return
			}
			w.Header().Set("Content-Type", "application/json; charset=utf-8")
			w.Header().Set("Cache-Control", "no-store")
			w.WriteHeader(http.StatusOK)
			_, _ = w.Write([]byte(`{"status":"stopping"}`))
			go func() {
				time.Sleep(150 * time.Millisecond)
				triggerShutdown()
			}()
			return
		}

		if r.Method != http.MethodGet && r.Method != http.MethodHead {
			http.Error(w, "Method not allowed", http.StatusMethodNotAllowed)
			return
		}

		// Clean and normalize request path
		clean := path.Clean("/" + urlPath)
		if strings.HasPrefix(clean, "/static/") {
			clean = "/" + strings.TrimPrefix(clean, "/static/")
		}
		rel := strings.TrimPrefix(clean, "/")
		if rel == "" {
			rel = "index.html"
		}

		target, ok := safeJoin(siteDir, rel)
		if !ok {
			http.Error(w, "Forbidden", http.StatusForbidden)
			return
		}

		info, err := os.Stat(target)
		if err == nil && info.IsDir() {
			indexPath := filepath.Join(target, "index.html")
			if iInfo, iErr := os.Stat(indexPath); iErr == nil && !iInfo.IsDir() {
				target = indexPath
				info = iInfo
			} else {
				err = os.ErrNotExist
			}
		}

		if err != nil && isSharedAssetPath(rel) {
			if sharedTarget, sOk := safeJoin(sharedDir, rel); sOk {
				if sInfo, sErr := os.Stat(sharedTarget); sErr == nil && !sInfo.IsDir() {
					target = sharedTarget
					info = sInfo
					err = nil
				}
			}
		}

		if err != nil {
			http.NotFound(w, r)
			return
		}

		f, openErr := os.Open(target)
		if openErr != nil {
			http.NotFound(w, r)
			return
		}
		defer f.Close()

		w.Header().Set("Content-Type", contentTypeForPath(target))
		w.Header().Set("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
		w.Header().Set("Pragma", "no-cache")
		w.Header().Set("Expires", "0")
		w.Header().Set("Access-Control-Allow-Origin", "*")
		w.Header().Set("Accept-Ranges", "bytes")

		http.ServeContent(w, r, filepath.Base(target), info.ModTime(), f)
	})
}

func main() {
	appDirFlag := flag.String("app-dir", "", "Optional path to the offline app/ directory")
	hostFlag := flag.String("host", "127.0.0.1", "Loopback host to bind (default 127.0.0.1)")
	portFlag := flag.Int("port", 34266, "Preferred base port for Portal (0 for OS-assigned ephemeral ports)")
	noBrowser := flag.Bool("no-browser", false, "Do not automatically open the default web browser")
	flag.Parse()

	host := strings.TrimSpace(*hostFlag)
	if host == "" {
		host = "127.0.0.1"
	}

	appDir, ok := findAppDir(*appDirFlag)
	if !ok {
		msg := "Could not find the 'app' folder next to this launcher.\n\n" +
			"Please extract (unzip) the entire ZIP archive to a normal folder first, " +
			"then run Deeper Dhamma from the extracted folder."
		showFatalNotice("Deeper Dhamma Offline", msg, !*noBrowser)
		os.Exit(1)
	}

	basePort := *portFlag
	siteOrder := []string{"portal", "dd", "bp", "map"}
	listeners := make(map[string]net.Listener, 4)
	bound := make(map[string]int, 4)

	for i, name := range siteOrder {
		pref := 0
		if basePort > 0 {
			pref = basePort + i
		}
		ln, actualPort, err := bindListener(host, pref)
		if err != nil {
			for _, prev := range listeners {
				_ = prev.Close()
			}
			showFatalNotice("Deeper Dhamma Offline", fmt.Sprintf("Failed to start local server for '%s': %v", name, err), !*noBrowser)
			os.Exit(1)
		}
		listeners[name] = ln
		bound[name] = actualPort
	}

	token, err := generateToken()
	if err != nil {
		for _, ln := range listeners {
			_ = ln.Close()
		}
		showFatalNotice("Deeper Dhamma Offline", fmt.Sprintf("Failed to generate session token: %v", err), !*noBrowser)
		os.Exit(1)
	}

	ports := sitePorts{
		Portal: bound["portal"],
		DD:     bound["dd"],
		BP:     bound["bp"],
		Map:    bound["map"],
	}
	rtCfg := runtimeConfig{
		OfflineLocal:  true,
		PortalPort:    ports.Portal,
		DDPort:        ports.DD,
		BPPort:        ports.BP,
		MapPort:       ports.Map,
		PortalURL:     fmt.Sprintf("http://%s:%d/", host, ports.Portal),
		DDURL:         fmt.Sprintf("http://%s:%d/", host, ports.DD),
		BPURL:         fmt.Sprintf("http://%s:%d/", host, ports.BP),
		MapURL:        fmt.Sprintf("http://%s:%d/", host, ports.Map),
		ShutdownURL:   fmt.Sprintf("http://%s:%d/__shutdown", host, ports.Portal),
		ShutdownToken: token,
	}
	rtJSON, _ := json.Marshal(rtCfg)
	rtJS := []byte("window.__OFFLINE_RUNTIME__ = " + string(rtJSON) + ";\n")

	sharedDir := filepath.Join(appDir, "shared")
	servers := make([]*http.Server, 0, 4)

	shutdownDone := make(chan struct{})
	var shutdownOnce sync.Once
	triggerShutdown := func() {
		shutdownOnce.Do(func() {
			ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
			defer cancel()
			var wg sync.WaitGroup
			for _, srv := range servers {
				wg.Add(1)
				go func(s *http.Server) {
					defer wg.Done()
					_ = s.Shutdown(ctx)
				}(srv)
			}
			wg.Wait()
			close(shutdownDone)
		})
	}

	for _, name := range siteOrder {
		siteDir := filepath.Join(appDir, name)
		srv := &http.Server{
			Handler: makeSiteHandler(
				name,
				siteDir,
				sharedDir,
				rtCfg,
				rtJS,
				ports,
				name == "portal",
				triggerShutdown,
			),
		}
		servers = append(servers, srv)
		ln := listeners[name]
		go func(s *http.Server, l net.Listener) {
			if serveErr := s.Serve(l); serveErr != nil && serveErr != http.ErrServerClosed {
				fmt.Fprintf(os.Stderr, "[!] Server error: %v\n", serveErr)
			}
		}(srv, ln)
	}

	fmt.Println("================================================================")
	fmt.Println("  Deeper Dhamma — Offline Local App")
	fmt.Println("================================================================")
	fmt.Printf("  Portal:        %s\n", rtCfg.PortalURL)
	fmt.Printf("  Deeper Dhamma: %s\n", rtCfg.DDURL)
	fmt.Printf("  BSWA Podcast:  %s\n", rtCfg.BPURL)
	fmt.Printf("  Ancient India: %s\n", rtCfg.MapURL)
	fmt.Println("----------------------------------------------------------------")
	fmt.Println("  Close this window or click \"Stop Offline Server\" on the")
	fmt.Println("  Portal page to stop.")
	fmt.Println("================================================================")

	if !*noBrowser {
		if bErr := openBrowser(rtCfg.PortalURL); bErr != nil {
			fmt.Fprintf(os.Stderr, "[!] Could not auto-open browser: %v\n", bErr)
			fmt.Fprintf(os.Stderr, "    Open this URL manually: %s\n", rtCfg.PortalURL)
		}
	}

	sigCh := make(chan os.Signal, 2)
	signal.Notify(sigCh, os.Interrupt, syscall.SIGTERM)

	select {
	case <-sigCh:
		fmt.Println("\nStopping Deeper Dhamma offline server...")
		triggerShutdown()
		<-shutdownDone
	case <-shutdownDone:
		fmt.Println("\nDeeper Dhamma offline server stopped.")
	}
}
