//go:build windows

package main

import (
	"fmt"
	"os"
	"os/exec"
	"syscall"
	"unsafe"
)

func openBrowser(url string) error {
	return exec.Command("rundll32", "url.dll,FileProtocolHandler", url).Start()
}

func showFatalNotice(title, message string, interactive bool) {
	fmt.Fprintf(os.Stderr, "\n[ERROR] %s\n%s\n\n", title, message)
	if !interactive {
		return
	}
	user32 := syscall.NewLazyDLL("user32.dll")
	msgBox := user32.NewProc("MessageBoxW")
	titlePtr, err1 := syscall.UTF16PtrFromString(title)
	msgPtr, err2 := syscall.UTF16PtrFromString(message)
	if err1 != nil || err2 != nil {
		return
	}
	const mbOK = 0x00000000
	const mbIconError = 0x00000010
	_, _, _ = msgBox.Call(0, uintptr(unsafe.Pointer(msgPtr)), uintptr(unsafe.Pointer(titlePtr)), mbOK|mbIconError)
}
