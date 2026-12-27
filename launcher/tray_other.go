//go:build !windows

package main

type traySiteItem struct {
	Code  string
	Label string
	URL   string
}

func startTray(primaryURL string, sites []traySiteItem, onQuit func()) (func(), error) {
	return func() {}, nil
}
