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
	"sort"
	"strings"
	"sync"
	"syscall"
	"time"
)

type siteSpec struct {
	Code  string `json:"code"`
	Label string `json:"label"`
}

type sitesManifest struct {
	Primary   string     `json:"primary"`
	SharedDir string     `json:"shared_dir"`
	Sites     []siteSpec `json:"sites"`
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

func isValidSiteCode(code string) bool {
	if code == "" || strings.ContainsAny(code, `/\`) || strings.HasPrefix(code, ".") || code == ".." {
		return false
	}
	return true
}

func hasSiteIndex(appDir, code string) bool {
	if !isValidSiteCode(code) {
		return false
	}
	info, err := os.Stat(filepath.Join(appDir, code, "index.html"))
	return err == nil && !info.IsDir()
}

func humanizeSiteLabel(code string) string {
	switch strings.ToLower(code) {
	case "portal":
		return "Portal"
	case "dd":
		return "Deeper Dhamma"
	case "bp":
		return "BSWA Podcast"
	case "map":
		return "Ancient India Map"
	case "all":
		return "Cross-Archive Search"
	}
	parts := strings.FieldsFunc(code, func(r rune) bool { return r == '_' || r == '-' })
	for i, p := range parts {
		if len(p) > 0 {
			parts[i] = strings.ToUpper(p[:1]) + p[1:]
		}
	}
	if len(parts) == 0 {
		return code
	}
	return strings.Join(parts, " ")
}

func discoverSites(appDir string) (primary string, sharedSubdir string, sites []siteSpec, ok bool) {
	sharedSubdir = "shared"
	manifestPath := filepath.Join(appDir, "sites.json")
	if raw, err := os.ReadFile(manifestPath); err == nil {
		var m sitesManifest
		if jErr := json.Unmarshal(raw, &m); jErr == nil {
			if strings.TrimSpace(m.SharedDir) != "" && isValidSiteCode(strings.TrimSpace(m.SharedDir)) {
				sharedSubdir = strings.TrimSpace(m.SharedDir)
			}
			seen := make(map[string]bool)
			for _, s := range m.Sites {
				code := strings.TrimSpace(s.Code)
				if !hasSiteIndex(appDir, code) || seen[code] {
					continue
				}
				seen[code] = true
				label := strings.TrimSpace(s.Label)
				if label == "" {
					label = humanizeSiteLabel(code)
				}
				sites = append(sites, siteSpec{Code: code, Label: label})
			}
			if len(sites) > 0 {
				p := strings.TrimSpace(m.Primary)
				if p != "" && seen[p] {
					primary = p
				} else if seen["portal"] {
					primary = "portal"
				} else {
					primary = sites[0].Code
				}
				return primary, sharedSubdir, sites, true
			}
		}
	}

	// Fallback directory auto-discovery (supports bundles without sites.json)
	entries, err := os.ReadDir(appDir)
	if err != nil {
		return "", sharedSubdir, nil, false
	}
	var codes []string
	for _, ent := range entries {
		if !ent.IsDir() {
			continue
		}
		name := ent.Name()
		if name == sharedSubdir || strings.HasPrefix(name, ".") || strings.HasPrefix(name, "_") {
			continue
		}
		if hasSiteIndex(appDir, name) {
			codes = append(codes, name)
		}
	}
	if len(codes) == 0 {
		return "", sharedSubdir, nil, false
	}
	sort.Strings(codes)
	hasPortal := false
	for _, c := range codes {
		if c == "portal" {
			hasPortal = true
			break
		}
	}
	if hasPortal {
		ordered := []string{"portal"}
		for _, c := range codes {
			if c != "portal" {
				ordered = append(ordered, c)
			}
		}
		codes = ordered
	}
	for _, c := range codes {
		sites = append(sites, siteSpec{Code: c, Label: humanizeSiteLabel(c)})
	}
	return sites[0].Code, sharedSubdir, sites, true
}

func findAppDir(override string) (string, string, string, []siteSpec, bool) {
	if override != "" {
		abs, err := filepath.Abs(override)
		if err == nil {
			if primary, sharedSub, sites, ok := discoverSites(abs); ok {
				return abs, primary, sharedSub, sites, true
			}
		}
		return abs, "", "shared", nil, false
	}

	exePath, err := os.Executable()
	if err != nil {
		return "", "", "shared", nil, false
	}
	if resolved, rErr := filepath.EvalSymlinks(exePath); rErr == nil {
		exePath = resolved
	}
	exeDir := filepath.Dir(exePath)

	candidates := []string{
		filepath.Join(exeDir, "app"),
		filepath.Clean(filepath.Join(exeDir, "..", "..", "..", "app")),
	}
	if cwd, cErr := os.Getwd(); cErr == nil {
		candidates = append(candidates, filepath.Join(cwd, "app"))
	}
	for _, c := range candidates {
		if primary, sharedSub, sites, ok := discoverSites(c); ok {
			return c, primary, sharedSub, sites, true
		}
	}
	return candidates[0], "", "shared", nil, false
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
	primaryCode string,
	siteCodes []string,
	siteDir string,
	sharedDir string,
	shutdownToken string,
	rtJS []byte,
	ports map[string]int,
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
				"primary":      primaryCode,
				"offlineLocal": true,
				"ports":        ports,
				"sites":        siteCodes,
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
			if len(provided) != len(shutdownToken) ||
				subtle.ConstantTimeCompare([]byte(provided), []byte(shutdownToken)) != 1 {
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

		// Transparent fallback to app/shared/ for any missing relative asset
		if err != nil {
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
	portFlag := flag.Int("port", 34266, "Preferred base port for primary site (0 for OS-assigned ephemeral ports)")
	noBrowser := flag.Bool("no-browser", false, "Do not automatically open the default web browser")
	noTray := flag.Bool("no-tray", false, "Disable the Windows system tray icon")
	flag.Parse()

	host := strings.TrimSpace(*hostFlag)
	if host == "" {
		host = "127.0.0.1"
	}

	appDir, primaryCode, sharedSubdir, sites, ok := findAppDir(*appDirFlag)
	if !ok {
		msg := "Could not find the 'app' folder next to this launcher.\n\n" +
			"Please extract (unzip) the entire ZIP archive to a normal folder first, " +
			"then run Deeper Dhamma from the extracted folder."
		showFatalNotice("Deeper Dhamma Offline", msg, !*noBrowser)
		os.Exit(1)
	}

	basePort := *portFlag
	listeners := make(map[string]net.Listener, len(sites))
	ports := make(map[string]int, len(sites))
	urls := make(map[string]string, len(sites))
	siteCodes := make([]string, 0, len(sites))

	// Put primary site first when assigning basePort + offset
	orderedSites := make([]siteSpec, 0, len(sites))
	for _, s := range sites {
		if s.Code == primaryCode {
			orderedSites = append(orderedSites, s)
			break
		}
	}
	for _, s := range sites {
		if s.Code != primaryCode {
			orderedSites = append(orderedSites, s)
		}
	}

	for i, s := range orderedSites {
		pref := 0
		if basePort > 0 {
			pref = basePort + i
		}
		ln, actualPort, err := bindListener(host, pref)
		if err != nil {
			for _, prev := range listeners {
				_ = prev.Close()
			}
			showFatalNotice("Deeper Dhamma Offline", fmt.Sprintf("Failed to start local server for '%s': %v", s.Code, err), !*noBrowser)
			os.Exit(1)
		}
		listeners[s.Code] = ln
		ports[s.Code] = actualPort
		urls[s.Code] = fmt.Sprintf("http://%s:%d/", host, actualPort)
		siteCodes = append(siteCodes, s.Code)
	}

	token, err := generateToken()
	if err != nil {
		for _, ln := range listeners {
			_ = ln.Close()
		}
		showFatalNotice("Deeper Dhamma Offline", fmt.Sprintf("Failed to generate session token: %v", err), !*noBrowser)
		os.Exit(1)
	}

	primaryURL := urls[primaryCode]
	shutdownURL := primaryURL + "__shutdown"

	rtMap := map[string]any{
		"offlineLocal":  true,
		"primary":       primaryCode,
		"ports":         ports,
		"urls":          urls,
		"shutdownUrl":   shutdownURL,
		"shutdownToken": token,
	}
	siteInfoMap := make(map[string]map[string]any, len(orderedSites))
	trayItems := make([]traySiteItem, 0, len(orderedSites))
	for _, s := range orderedSites {
		rtMap[s.Code+"Port"] = ports[s.Code]
		rtMap[s.Code+"Url"] = urls[s.Code]
		siteInfoMap[s.Code] = map[string]any{
			"code":  s.Code,
			"label": s.Label,
			"port":  ports[s.Code],
			"url":   urls[s.Code],
		}
		trayItems = append(trayItems, traySiteItem{
			Code:  s.Code,
			Label: s.Label,
			URL:   urls[s.Code],
		})
	}
	rtMap["sites"] = siteInfoMap

	rtJSON, _ := json.Marshal(rtMap)
	rtJS := []byte("window.__OFFLINE_RUNTIME__ = " + string(rtJSON) + ";\n")

	sharedDir := filepath.Join(appDir, sharedSubdir)
	servers := make([]*http.Server, 0, len(orderedSites))

	shutdownDone := make(chan struct{})
	var shutdownOnce sync.Once
	var stopTrayFn func() = func() {}
	var stopTrayMu sync.Mutex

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
			stopTrayMu.Lock()
			fn := stopTrayFn
			stopTrayMu.Unlock()
			fn()
			close(shutdownDone)
		})
	}

	for _, s := range orderedSites {
		siteDir := filepath.Join(appDir, s.Code)
		srv := &http.Server{
			Handler: makeSiteHandler(
				s.Code,
				primaryCode,
				siteCodes,
				siteDir,
				sharedDir,
				token,
				rtJS,
				ports,
				s.Code == primaryCode,
				triggerShutdown,
			),
		}
		servers = append(servers, srv)
		ln := listeners[s.Code]
		go func(server *http.Server, l net.Listener) {
			if serveErr := server.Serve(l); serveErr != nil && serveErr != http.ErrServerClosed {
				fmt.Fprintf(os.Stderr, "[!] Server error: %v\n", serveErr)
			}
		}(srv, ln)
	}

	if !*noTray {
		fn, tErr := startTray(primaryURL, trayItems, triggerShutdown)
		if tErr != nil {
			fmt.Fprintf(os.Stderr, "[!] System tray unavailable: %v\n", tErr)
		} else {
			stopTrayMu.Lock()
			stopTrayFn = fn
			stopTrayMu.Unlock()
		}
	}

	fmt.Println("================================================================")
	fmt.Println("  Deeper Dhamma — Offline Local App")
	fmt.Println("================================================================")
	for _, s := range orderedSites {
		fmt.Printf("  %-14s %s\n", s.Label+":", urls[s.Code])
	}
	fmt.Println("----------------------------------------------------------------")
	fmt.Println("  Click \"Stop Offline Server\" on the Portal page, right-click")
	fmt.Println("  the tray icon -> Quit, or press Ctrl+C to stop.")
	fmt.Println("================================================================")

	if !*noBrowser {
		if bErr := openBrowser(primaryURL); bErr != nil {
			fmt.Fprintf(os.Stderr, "[!] Could not auto-open browser: %v\n", bErr)
			fmt.Fprintf(os.Stderr, "    Open this URL manually: %s\n", primaryURL)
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
