//go:build !windows

package main

import (
	"fmt"
	"os"
	"os/exec"
	"runtime"
	"strings"
)

func openBrowser(url string) error {
	switch runtime.GOOS {
	case "darwin":
		return exec.Command("open", url).Start()
	default:
		return exec.Command("xdg-open", url).Start()
	}
}

func showFatalNotice(title, message string, interactive bool) {
	fmt.Fprintf(os.Stderr, "\n[ERROR] %s\n%s\n\n", title, message)
	if !interactive || runtime.GOOS != "darwin" {
		return
	}
	escTitle := strings.ReplaceAll(title, `"`, `\"`)
	escMsg := strings.ReplaceAll(message, `"`, `\"`)
	script := fmt.Sprintf(`display alert "%s" message "%s" as critical`, escTitle, escMsg)
	_ = exec.Command("osascript", "-e", script).Run()
}
