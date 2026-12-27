//go:build windows

package main

import (
	"bytes"
	_ "embed"
	"fmt"
	"image"
	"image/color"
	"image/png"
	"os"
	"runtime"
	"sync"
	"syscall"
	"unsafe"
)

//go:embed tray_icon.png
var trayIcon64PNG []byte

//go:embed tray_icon_16.png
var trayIcon16PNG []byte

//go:embed tray_icon_20.png
var trayIcon20PNG []byte

//go:embed tray_icon_24.png
var trayIcon24PNG []byte

//go:embed tray_icon_28.png
var trayIcon28PNG []byte

//go:embed tray_icon_32.png
var trayIcon32PNG []byte

const (
	wmNull          = 0x0000
	wmDestroy       = 0x0002
	wmClose         = 0x0010
	wmSettingChange = 0x001A
	wmContextMenu   = 0x007B
	wmLButtonUp     = 0x0202
	wmLButtonDblClk = 0x0203
	wmRButtonUp     = 0x0205
	wmTray          = 0x8000 + 1

	nimAdd    = 0x00000000
	nimModify = 0x00000001
	nimDelete = 0x00000002

	hkeyCurrentUser = uintptr(0x80000001)
	rrfRtRegDword   = uintptr(0x00000010)

	nifMessage = 0x00000001
	nifIcon    = 0x00000002
	nifTip     = 0x00000004

	mfString    = 0x00000000
	mfSeparator = 0x00000800

	tpmLeftAlign   = 0x0000
	tpmReturnCmd   = 0x0100
	tpmRightButton = 0x0002
	tpmBottomAlign = 0x0020

	idiApplication = 32512
	swHide         = 0

	smCxSmIcon = 49
	smCySmIcon = 50

	trayMenuSiteBase = 1000
	trayMenuQuitID   = 9000
)

var (
	modAdvapi32              = syscall.NewLazyDLL("advapi32.dll")
	modKernel32              = syscall.NewLazyDLL("kernel32.dll")
	modUser32                = syscall.NewLazyDLL("user32.dll")
	modShell32               = syscall.NewLazyDLL("shell32.dll")
	procRegGetValueW         = modAdvapi32.NewProc("RegGetValueW")
	procGetModuleHandleW     = modKernel32.NewProc("GetModuleHandleW")
	procRegisterClassExW     = modUser32.NewProc("RegisterClassExW")
	procCreateWindowExW      = modUser32.NewProc("CreateWindowExW")
	procDefWindowProcW       = modUser32.NewProc("DefWindowProcW")
	procDestroyWindow        = modUser32.NewProc("DestroyWindow")
	procPostQuitMessage      = modUser32.NewProc("PostQuitMessage")
	procGetMessageW          = modUser32.NewProc("GetMessageW")
	procTranslateMessage     = modUser32.NewProc("TranslateMessage")
	procDispatchMessageW     = modUser32.NewProc("DispatchMessageW")
	procPostMessageW         = modUser32.NewProc("PostMessageW")
	procLoadIconW            = modUser32.NewProc("LoadIconW")
	procCreateIconFromResEx  = modUser32.NewProc("CreateIconFromResourceEx")
	procDestroyIcon          = modUser32.NewProc("DestroyIcon")
	procCreatePopupMenu      = modUser32.NewProc("CreatePopupMenu")
	procAppendMenuW          = modUser32.NewProc("AppendMenuW")
	procSetMenuDefaultItem   = modUser32.NewProc("SetMenuDefaultItem")
	procTrackPopupMenu       = modUser32.NewProc("TrackPopupMenu")
	procDestroyMenu          = modUser32.NewProc("DestroyMenu")
	procSetForegroundWindow  = modUser32.NewProc("SetForegroundWindow")
	procGetCursorPos                 = modUser32.NewProc("GetCursorPos")
	procGetSystemMetrics             = modUser32.NewProc("GetSystemMetrics")
	procSetProcessDPIAware           = modUser32.NewProc("SetProcessDPIAware")
	procSetProcessDpiAwarenessContext = modUser32.NewProc("SetProcessDpiAwarenessContext")
	procShellNotifyIconW             = modShell32.NewProc("Shell_NotifyIconW")
)

type point struct {
	X, Y int32
}

type msg struct {
	Hwnd     uintptr
	Message  uint32
	WParam   uintptr
	LParam   uintptr
	Time     uint32
	Pt       point
	LPrivate uint32
}

type wndClassExW struct {
	CbSize        uint32
	Style         uint32
	LpfnWndProc   uintptr
	CbClsExtra    int32
	CbWndExtra    int32
	HInstance     uintptr
	HIcon         uintptr
	HCursor       uintptr
	HbrBackground uintptr
	LpszMenuName  *uint16
	LpszClassName *uint16
	HIconSm       uintptr
}

type notifyIconDataW struct {
	CbSize           uint32
	Hwnd             uintptr
	UID              uint32
	UFlags           uint32
	UCallbackMessage uint32
	HIcon            uintptr
	SzTip            [128]uint16
	DwState          uint32
	DwStateMask      uint32
	SzInfo           [256]uint16
	UVersion         uint32
	SzInfoTitle      [64]uint16
	DwInfoFlags      uint32
	GuidItem         [16]byte
	HBalloonIcon     uintptr
}

type traySiteItem struct {
	Code  string
	Label string
	URL   string
}

type trayState struct {
	primaryURL string
	sites      []traySiteItem
	onQuit     func()
	hwnd       uintptr
	hIcon      uintptr
	ownsIcon   bool
	lightTheme bool
	nid        notifyIconDataW
}

var (
	activeTrayMu sync.Mutex
	activeTray   *trayState
)

func enablePerMonitorDPI() {
	// DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = (DPI_AWARENESS_CONTEXT)-4
	const dpiContextPerMonitorAwareV2 = ^uintptr(3)
	if procSetProcessDpiAwarenessContext.Find() == nil {
		if r, _, _ := procSetProcessDpiAwarenessContext.Call(dpiContextPerMonitorAwareV2); r != 0 {
			return
		}
	}
	if procSetProcessDPIAware.Find() == nil {
		_, _, _ = procSetProcessDPIAware.Call()
	}
}

func selectTrayIconPNG(size int) []byte {
	switch {
	case size <= 16:
		return trayIcon16PNG
	case size <= 20:
		return trayIcon20PNG
	case size <= 24:
		return trayIcon24PNG
	case size <= 28:
		return trayIcon28PNG
	case size <= 32:
		return trayIcon32PNG
	default:
		return trayIcon64PNG
	}
}

func systemUsesLightTheme() bool {
	if procRegGetValueW.Find() != nil {
		return false
	}
	subKey, err := syscall.UTF16PtrFromString(`Software\Microsoft\Windows\CurrentVersion\Themes\Personalize`)
	if err != nil {
		return false
	}
	valueName, err := syscall.UTF16PtrFromString("SystemUsesLightTheme")
	if err != nil {
		return false
	}
	var val uint32
	size := uint32(unsafe.Sizeof(val))
	ret, _, _ := procRegGetValueW.Call(
		hkeyCurrentUser,
		uintptr(unsafe.Pointer(subKey)),
		uintptr(unsafe.Pointer(valueName)),
		rrfRtRegDword,
		0,
		uintptr(unsafe.Pointer(&val)),
		uintptr(unsafe.Pointer(&size)),
	)
	if ret != 0 {
		// Default to white icon (dark taskbar) when unavailable (e.g. older Windows 10)
		return false
	}
	return val != 0
}

func tintTrayIconPNG(srcPNG []byte, lightTaskbar bool) []byte {
	if lightTaskbar || len(srcPNG) == 0 {
		return srcPNG
	}
	srcImg, err := png.Decode(bytes.NewReader(srcPNG))
	if err != nil {
		return srcPNG
	}
	b := srcImg.Bounds()
	out := image.NewNRGBA(b)
	for y := b.Min.Y; y < b.Max.Y; y++ {
		for x := b.Min.X; x < b.Max.X; x++ {
			_, _, _, a16 := srcImg.At(x, y).RGBA()
			a := uint8(a16 >> 8)
			if a > 0 {
				out.SetNRGBA(x, y, color.NRGBA{R: 255, G: 255, B: 255, A: a})
			} else {
				out.SetNRGBA(x, y, color.NRGBA{R: 0, G: 0, B: 0, A: 0})
			}
		}
	}
	var buf bytes.Buffer
	if err := png.Encode(&buf, out); err != nil {
		return srcPNG
	}
	return buf.Bytes()
}

func loadTrayIcon(lightTaskbar bool) (uintptr, bool) {
	cx, _, _ := procGetSystemMetrics.Call(smCxSmIcon)
	cy, _, _ := procGetSystemMetrics.Call(smCySmIcon)
	if cx == 0 || cy == 0 {
		cx, cy = 24, 24
	}
	pngBytes := tintTrayIconPNG(selectTrayIconPNG(int(cx)), lightTaskbar)
	if len(pngBytes) > 0 {
		hIcon, _, _ := procCreateIconFromResEx.Call(
			uintptr(unsafe.Pointer(&pngBytes[0])),
			uintptr(len(pngBytes)),
			1,          // TRUE = icon (not cursor)
			0x00030000, // default format version
			cx,
			cy,
			0,
		)
		if hIcon != 0 {
			return hIcon, true
		}
	}
	hIcon, _, _ := procLoadIconW.Call(0, uintptr(idiApplication))
	return hIcon, false
}

func refreshTrayIconTheme() {
	newLight := systemUsesLightTheme()
	activeTrayMu.Lock()
	ts := activeTray
	if ts == nil || ts.nid.Hwnd == 0 || ts.lightTheme == newLight {
		activeTrayMu.Unlock()
		return
	}
	activeTrayMu.Unlock()

	newIcon, newOwns := loadTrayIcon(newLight)
	if newIcon == 0 {
		return
	}

	var oldIcon uintptr
	var oldOwns bool
	var destroyNew bool

	activeTrayMu.Lock()
	ts = activeTray
	if ts == nil || ts.nid.Hwnd == 0 || ts.lightTheme == newLight {
		destroyNew = newOwns
	} else {
		mod := ts.nid
		mod.UFlags = nifIcon
		mod.HIcon = newIcon
		ok, _, _ := procShellNotifyIconW.Call(nimModify, uintptr(unsafe.Pointer(&mod)))
		if ok == 0 {
			destroyNew = newOwns
		} else {
			oldIcon = ts.hIcon
			oldOwns = ts.ownsIcon
			ts.hIcon = newIcon
			ts.ownsIcon = newOwns
			ts.lightTheme = newLight
			ts.nid.HIcon = newIcon
		}
	}
	activeTrayMu.Unlock()

	if destroyNew && newIcon != 0 {
		_, _, _ = procDestroyIcon.Call(newIcon)
	}
	if oldOwns && oldIcon != 0 {
		_, _, _ = procDestroyIcon.Call(oldIcon)
	}
}

func showTrayMenu(ts *trayState) {
	hMenu, _, _ := procCreatePopupMenu.Call()
	if hMenu == 0 {
		return
	}
	defer procDestroyMenu.Call(hMenu)

	for i, item := range ts.sites {
		labelPtr, err := syscall.UTF16PtrFromString("Open " + item.Label)
		if err != nil {
			continue
		}
		_, _, _ = procAppendMenuW.Call(hMenu, mfString, uintptr(trayMenuSiteBase+i), uintptr(unsafe.Pointer(labelPtr)))
	}
	if len(ts.sites) > 0 {
		_, _, _ = procSetMenuDefaultItem.Call(hMenu, uintptr(trayMenuSiteBase), 0)
		_, _, _ = procAppendMenuW.Call(hMenu, mfSeparator, 0, 0)
	}
	quitPtr, err := syscall.UTF16PtrFromString("Quit Deeper Dhamma")
	if err == nil {
		_, _, _ = procAppendMenuW.Call(hMenu, mfString, uintptr(trayMenuQuitID), uintptr(unsafe.Pointer(quitPtr)))
	}

	var pt point
	_, _, _ = procGetCursorPos.Call(uintptr(unsafe.Pointer(&pt)))
	_, _, _ = procSetForegroundWindow.Call(ts.hwnd)
	cmdID, _, _ := procTrackPopupMenu.Call(
		hMenu,
		tpmLeftAlign|tpmBottomAlign|tpmRightButton|tpmReturnCmd,
		uintptr(pt.X),
		uintptr(pt.Y),
		0,
		ts.hwnd,
		0,
	)
	_, _, _ = procPostMessageW.Call(ts.hwnd, wmNull, 0, 0)

	id := int(cmdID)
	if id == trayMenuQuitID {
		if ts.onQuit != nil {
			go ts.onQuit()
		}
		return
	}
	if id >= trayMenuSiteBase && id < trayMenuSiteBase+len(ts.sites) {
		target := ts.sites[id-trayMenuSiteBase].URL
		go func() {
			if bErr := openBrowser(target); bErr != nil {
				fmt.Fprintf(os.Stderr, "[!] Could not open browser for %s: %v\n", target, bErr)
			}
		}()
	}
}

func trayWndProc(hwnd uintptr, message uint32, wParam, lParam uintptr) uintptr {
	switch message {
	case wmTray:
		activeTrayMu.Lock()
		ts := activeTray
		activeTrayMu.Unlock()
		if ts != nil {
			switch uint32(lParam) {
			case wmLButtonUp, wmLButtonDblClk:
				go func() {
					_ = openBrowser(ts.primaryURL)
				}()
			case wmRButtonUp, wmContextMenu:
				showTrayMenu(ts)
			}
		}
		return 0
	case wmSettingChange:
		refreshTrayIconTheme()
		return 0
	case wmClose:
		_, _, _ = procDestroyWindow.Call(hwnd)
		return 0
	case wmDestroy:
		activeTrayMu.Lock()
		ts := activeTray
		activeTrayMu.Unlock()
		if ts != nil && ts.nid.Hwnd != 0 {
			_, _, _ = procShellNotifyIconW.Call(nimDelete, uintptr(unsafe.Pointer(&ts.nid)))
			ts.nid.Hwnd = 0
		}
		_, _, _ = procPostQuitMessage.Call(0)
		return 0
	}
	ret, _, _ := procDefWindowProcW.Call(hwnd, uintptr(message), wParam, lParam)
	return ret
}

func startTray(primaryURL string, sites []traySiteItem, onQuit func()) (func(), error) {
	enablePerMonitorDPI()
	readyCh := make(chan error, 1)
	doneCh := make(chan struct{})
	ts := &trayState{
		primaryURL: primaryURL,
		sites:      sites,
		onQuit:     onQuit,
	}

	go func() {
		runtime.LockOSThread()
		defer runtime.UnlockOSThread()
		defer close(doneCh)

		hInstance, _, _ := procGetModuleHandleW.Call(0)
		className, err := syscall.UTF16PtrFromString("DeeperDhammaOfflineTrayClass")
		if err != nil {
			readyCh <- err
			return
		}
		windowTitle, err := syscall.UTF16PtrFromString("Deeper Dhamma Offline")
		if err != nil {
			readyCh <- err
			return
		}

		lightTheme := systemUsesLightTheme()
		hIcon, ownsIcon := loadTrayIcon(lightTheme)
		ts.hIcon = hIcon
		ts.ownsIcon = ownsIcon
		ts.lightTheme = lightTheme
		defer func() {
			activeTrayMu.Lock()
			curIcon := ts.hIcon
			curOwns := ts.ownsIcon
			ts.hIcon = 0
			ts.ownsIcon = false
			activeTrayMu.Unlock()
			if curOwns && curIcon != 0 {
				_, _, _ = procDestroyIcon.Call(curIcon)
			}
		}()

		wc := wndClassExW{
			CbSize:        uint32(unsafe.Sizeof(wndClassExW{})),
			LpfnWndProc:   syscall.NewCallback(trayWndProc),
			HInstance:     hInstance,
			HIcon:         hIcon,
			LpszClassName: className,
			HIconSm:       hIcon,
		}
		atom, _, regErr := procRegisterClassExW.Call(uintptr(unsafe.Pointer(&wc)))
		if atom == 0 {
			readyCh <- fmt.Errorf("RegisterClassExW failed: %w", regErr)
			return
		}

		hwnd, _, createErr := procCreateWindowExW.Call(
			0,
			uintptr(unsafe.Pointer(className)),
			uintptr(unsafe.Pointer(windowTitle)),
			0,
			0, 0, 0, 0,
			0, 0,
			hInstance,
			0,
		)
		if hwnd == 0 {
			readyCh <- fmt.Errorf("CreateWindowExW failed: %w", createErr)
			return
		}
		ts.hwnd = hwnd

		nid := notifyIconDataW{
			CbSize:           uint32(unsafe.Sizeof(notifyIconDataW{})),
			Hwnd:             hwnd,
			UID:              1,
			UFlags:           nifMessage | nifIcon | nifTip,
			UCallbackMessage: wmTray,
			HIcon:            hIcon,
		}
		if tip, tErr := syscall.UTF16FromString("Deeper Dhamma Offline"); tErr == nil {
			copy(nid.SzTip[:], tip)
		}
		ts.nid = nid

		activeTrayMu.Lock()
		activeTray = ts
		activeTrayMu.Unlock()

		ok, _, addErr := procShellNotifyIconW.Call(nimAdd, uintptr(unsafe.Pointer(&ts.nid)))
		if ok == 0 {
			_, _, _ = procDestroyWindow.Call(hwnd)
			activeTrayMu.Lock()
			activeTray = nil
			activeTrayMu.Unlock()
			readyCh <- fmt.Errorf("Shell_NotifyIconW failed: %w", addErr)
			return
		}

		// Keep hidden window alive without displaying it
		_, _, _ = procShowWindowSafe(hwnd)
		readyCh <- nil

		var m msg
		for {
			ret, _, _ := procGetMessageW.Call(uintptr(unsafe.Pointer(&m)), 0, 0, 0)
			if int32(ret) <= 0 {
				break
			}
			_, _, _ = procTranslateMessage.Call(uintptr(unsafe.Pointer(&m)))
			_, _, _ = procDispatchMessageW.Call(uintptr(unsafe.Pointer(&m)))
		}

		activeTrayMu.Lock()
		activeTray = nil
		activeTrayMu.Unlock()
	}()

	if err := <-readyCh; err != nil {
		return func() {}, err
	}

	var stopOnce sync.Once
	stopFn := func() {
		stopOnce.Do(func() {
			if ts.hwnd != 0 {
				_, _, _ = procPostMessageW.Call(ts.hwnd, wmClose, 0, 0)
			}
			<-doneCh
		})
	}
	return stopFn, nil
}

func procShowWindowSafe(hwnd uintptr) (uintptr, uintptr, error) {
	showWin := modUser32.NewProc("ShowWindow")
	return showWin.Call(hwnd, uintptr(swHide))
}
