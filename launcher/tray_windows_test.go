//go:build windows

package main

import (
	"bytes"
	"image/png"
	"testing"
)

func TestTintTrayIconPNG(t *testing.T) {
	lightOut := tintTrayIconPNG(trayIcon32PNG, true)
	if !bytes.Equal(lightOut, trayIcon32PNG) {
		t.Fatal("expected lightTaskbar=true to return original PNG bytes unchanged")
	}

	darkOut := tintTrayIconPNG(trayIcon32PNG, false)
	if len(darkOut) == 0 {
		t.Fatal("expected dark taskbar tinted PNG to be non-empty")
	}

	srcImg, err := png.Decode(bytes.NewReader(trayIcon32PNG))
	if err != nil {
		t.Fatalf("failed to decode source trayIcon32PNG: %v", err)
	}
	dstImg, err := png.Decode(bytes.NewReader(darkOut))
	if err != nil {
		t.Fatalf("failed to decode dark tinted PNG: %v", err)
	}

	b := srcImg.Bounds()
	if dstImg.Bounds() != b {
		t.Fatalf("expected bounds %v, got %v", b, dstImg.Bounds())
	}

	visible := 0
	for y := b.Min.Y; y < b.Max.Y; y++ {
		for x := b.Min.X; x < b.Max.X; x++ {
			_, _, _, sa16 := srcImg.At(x, y).RGBA()
			dr16, dg16, db16, da16 := dstImg.At(x, y).RGBA()
			sa := uint8(sa16 >> 8)
			da := uint8(da16 >> 8)
			if da != sa {
				t.Fatalf("alpha mismatch at (%d,%d): want %d, got %d", x, y, sa, da)
			}
			if sa > 0 {
				visible++
				// Compare in NRGBA (un-premultiplied) space for RGB==255
				r := uint8((dr16 * 255) / da16)
				g := uint8((dg16 * 255) / da16)
				bl := uint8((db16 * 255) / da16)
				if r != 255 || g != 255 || bl != 255 {
					t.Fatalf("expected white pixel at (%d,%d) with alpha %d, got rgb(%d,%d,%d)", x, y, da, r, g, bl)
				}
			} else if dr16 != 0 || dg16 != 0 || db16 != 0 || da16 != 0 {
				t.Fatalf("expected transparent pixel at (%d,%d), got rgba16(%d,%d,%d,%d)", x, y, dr16, dg16, db16, da16)
			}
		}
	}
	if visible == 0 {
		t.Fatal("expected non-zero visible pixels in tinted tray icon")
	}
}

func TestLoadTrayIconBothThemes(t *testing.T) {
	for _, light := range []bool{true, false} {
		hIcon, owns := loadTrayIcon(light)
		if hIcon == 0 {
			t.Fatalf("loadTrayIcon(%v) returned zero handle", light)
		}
		if !owns {
			t.Fatalf("loadTrayIcon(%v) expected ownsIcon=true", light)
		}
		_, _, _ = procDestroyIcon.Call(hIcon)
	}
}

func TestSystemUsesLightThemeNoPanic(t *testing.T) {
	light := systemUsesLightTheme()
	t.Logf("Detected SystemUsesLightTheme=%v", light)
}
