package utils

import (
	"context"
	"fmt"
	"io"
	"log/slog"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"
	"time"

	"musicbot/internal/assets"
)

var (
	fontOnce sync.Once
	fontPath string
)

func ensureFont() string {
	fontOnce.Do(func() {
		p := filepath.Join(os.TempDir(), "music_banner_font.ttf")
		if err := os.WriteFile(p, assets.FontBold, 0644); err == nil {
			fontPath = p
		}
	})
	return fontPath
}

func downloadTo(url, dst string) error {
	client := &http.Client{Timeout: 15 * time.Second}
	req, err := http.NewRequest(http.MethodGet, url, nil)
	if err != nil {
		return err
	}
	req.Header.Set("User-Agent", "Mozilla/5.0")

	resp, err := client.Do(req)
	if err != nil {
		return err
	}
	defer resp.Body.Close()

	if resp.StatusCode != http.StatusOK {
		return fmt.Errorf("thumbnail download failed: status %d", resp.StatusCode)
	}

	f, err := os.Create(dst)
	if err != nil {
		return err
	}
	defer f.Close()

	_, err = io.Copy(f, io.LimitReader(resp.Body, 10<<20))
	return err
}

// wrapTitle splits a title into at most two lines of about max runes each.
func wrapTitle(s string, max int) (string, string) {
	s = strings.TrimSpace(s)
	r := []rune(s)
	if len(r) <= max {
		return s, " "
	}

	cut := max
	for i := max; i > max/2; i-- {
		if r[i] == ' ' {
			cut = i
			break
		}
	}

	line1 := strings.TrimSpace(string(r[:cut]))
	rest := []rune(strings.TrimSpace(string(r[cut:])))
	if len(rest) > max {
		rest = append(rest[:max-1], '…')
	}
	line2 := string(rest)
	if line2 == "" {
		line2 = " "
	}
	return line1, line2
}

// RenderBanner builds the now-playing banner (album art, title, progress bar and
// controls drawn on a blurred background). If the banner cannot be drawn, the plain
// thumbnail is returned instead. The returned func removes all temp files.
func RenderBanner(thumbURL, title, artist, duration string) (string, func(), error) {
	dir, err := os.MkdirTemp("", "banner_")
	if err != nil {
		return "", func() {}, err
	}
	cleanup := func() { _ = os.RemoveAll(dir) }

	thumb := filepath.Join(dir, "thumb.jpg")
	if strings.TrimSpace(thumbURL) == "" || downloadTo(thumbURL, thumb) != nil {
		// No usable thumbnail: use the default cover so the frame is always drawn.
		if err := os.WriteFile(thumb, assets.DefaultPFP, 0644); err != nil {
			cleanup()
			return "", func() {}, err
		}
	}

	out := filepath.Join(dir, "banner.jpg")
	font := ensureFont()
	if font != "" {
		err := drawBanner(dir, thumb, font, out, title, artist, duration, true)
		if err == nil {
			return out, cleanup, nil
		}
		slog.Warn("[banner] full banner failed, trying without text", "error", err)
	}

	if err := drawBanner(dir, thumb, font, out, title, artist, duration, false); err == nil {
		return out, cleanup, nil
	} else {
		slog.Warn("[banner] frame banner failed, using plain thumbnail", "error", err)
	}

	return thumb, cleanup, nil
}

func drawBanner(dir, thumb, font, out, title, artist, duration string, withText bool) error {
	line1, line2 := wrapTitle(title, 22)

	texts := map[string]string{
		"t1":   line1,
		"t2":   line2,
		"zero": "0:00",
		"dur":  duration,
		"dot":  "\u25cf",
		"shuf": "\u21c4",
		"prev": "\u25c0\u25c0",
		"tri":  "\u25b6",
		"next": "\u25b6\u25b6",
		"rep":  "\u21bb",
	}
	if withText {
		for name, text := range texts {
			if err := os.WriteFile(filepath.Join(dir, name+".txt"), []byte(text), 0644); err != nil {
				return err
			}
		}
	}

	dt := func(name string, size int, color, x, y string) string {
		return fmt.Sprintf("drawtext=fontfile=%s:textfile=%s:expansion=none:fontsize=%d:fontcolor=%s:x=%s:y=%s",
			font, filepath.Join(dir, name+".txt"), size, color, x, y)
	}

	base := strings.Join([]string{
		`[0:v]split=2[bgsrc][artsrc];`,
		`[bgsrc]scale=24:14:flags=area,gblur=sigma=3,scale=1280:720:flags=bicubic,eq=brightness=-0.02:saturation=1.5:contrast=1.08[bg];`,
		`[artsrc]crop='min(iw,ih)':'min(iw,ih)',scale=460:460,format=yuva420p,geq=lum='lum(X,Y)':cb='cb(X,Y)':cr='cr(X,Y)':a='255*lte(hypot(max(abs(X-W/2)-(W/2-26),0),max(abs(Y-H/2)-(H/2-26),0)),26)'[art];`,
		`[bg][art]overlay=112:126:format=auto,`,
		`drawbox=x=640:y=402:w=530:h=4:color=white@0.4:t=fill`,
	}, "")

	filter := base
	if withText {
		filter = base + "," + strings.Join([]string{
			dt("t1", 40, "white", "640", "250"),
			dt("t2", 40, "white", "640", "304"),
			dt("dot", 30, "white", "632", "386"),
			dt("zero", 22, "white@0.85", "640", "440"),
			dt("dur", 22, "white@0.85", "1170-tw", "440"),
			dt("shuf", 44, "white", "640", "490"),
			dt("prev", 40, "white", "740", "492"),
			dt("dot", 96, "white", "858", "464"),
			dt("tri", 38, "black@0.7", "886", "489"),
			dt("next", 40, "white", "1000", "492"),
			dt("rep", 44, "white", "1126", "490"),
		}, ",")
	}

	ctx, cancel := context.WithTimeout(context.Background(), 25*time.Second)
	defer cancel()

	cmd := exec.CommandContext(ctx, "ffmpeg", "-y", "-loglevel", "error",
		"-i", thumb, "-filter_complex", filter, "-frames:v", "1", "-q:v", "2", out)
	if b, err := cmd.CombinedOutput(); err != nil {
		return fmt.Errorf("ffmpeg banner failed: %w: %s", err, strings.TrimSpace(string(b)))
	}

	if st, err := os.Stat(out); err != nil || st.Size() == 0 {
		return fmt.Errorf("banner file missing")
	}
	return nil
}
