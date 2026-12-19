package utils

import (
	"fmt"
	"html"
	"regexp"
	"strings"

	"musicbot/internal/config"

	"github.com/AshokShau/gotdbot"
)

var tokenRe = regexp.MustCompile(`\S+|\s+`)

var entityRe = regexp.MustCompile(`&#?[a-zA-Z0-9]{1,8};`)

// styleToken converts the letters of one word to small caps. Commands, mentions,
// links and HTML entities are left untouched so they keep working.
func styleToken(tok string) string {
	if strings.ContainsAny(tok, "/@") || strings.Contains(tok, "://") {
		return tok
	}

	var b strings.Builder
	last := 0
	for _, loc := range entityRe.FindAllStringIndex(tok, -1) {
		b.WriteString(SmallCaps(tok[last:loc[0]]))
		b.WriteString(tok[loc[0]:loc[1]])
		last = loc[1]
	}
	b.WriteString(SmallCaps(tok[last:]))
	return b.String()
}

func styleRun(s string) string {
	var b strings.Builder
	for _, tok := range tokenRe.FindAllString(s, -1) {
		if strings.TrimSpace(tok) == "" {
			b.WriteString(tok)
		} else {
			b.WriteString(styleToken(tok))
		}
	}
	return b.String()
}

// styleBlock styles one block of HTML (no blank lines) without wrapping it.
func styleBlock(text string) string {
	var b strings.Builder
	skip := 0
	i := 0
	for i < len(text) {
		if text[i] == '<' {
			j := strings.IndexByte(text[i:], '>')
			if j < 0 {
				b.WriteString(text[i:])
				break
			}
			tag := text[i : i+j+1]
			low := strings.ToLower(tag)
			switch {
			case strings.HasPrefix(low, "<code"), strings.HasPrefix(low, "<pre"), strings.HasPrefix(low, "<a "), strings.HasPrefix(low, "<a>"):
				skip++
			case strings.HasPrefix(low, "</code"), strings.HasPrefix(low, "</pre"), strings.HasPrefix(low, "</a"):
				if skip > 0 {
					skip--
				}
			}
			b.WriteString(tag)
			i += j + 1
			continue
		}

		end := len(text)
		if j := strings.IndexByte(text[i:], '<'); j >= 0 {
			end = i + j
		}
		run := text[i:end]
		if skip > 0 {
			b.WriteString(run)
		} else {
			b.WriteString(styleRun(run))
		}
		i = end
	}
	return b.String()
}

// StyleHTML turns an HTML message into the quote-box + small-caps style. Every
// paragraph (separated by a blank line) becomes its own quote box.
func StyleHTML(text string) string {
	if strings.TrimSpace(text) == "" || strings.Contains(text, "<blockquote") || strings.Contains(text, "<tg-emoji") {
		return text
	}

	parts := []string{text}
	if !strings.Contains(text, "<pre") {
		parts = strings.Split(text, "\n\n")
	}

	boxes := make([]string, 0, len(parts))
	for _, part := range parts {
		if strings.TrimSpace(part) == "" {
			continue
		}
		boxes = append(boxes, "<blockquote>"+styleBlock(strings.Trim(part, "\n"))+"</blockquote>")
	}
	return strings.Join(boxes, "\n")
}

// StylePlain escapes plain text and turns it into the quote-box + small-caps style.
func StylePlain(text string) string {
	return StyleHTML(html.EscapeString(text))
}

func styleByMode(text, mode string) (string, string) {
	switch mode {
	case "":
		return StylePlain(text), "HTML"
	case "HTML":
		return StyleHTML(text), "HTML"
	default:
		return text, mode
	}
}

// ReplyText replies to a message using the styled message design.
func ReplyText(m *gotdbot.Message, c *gotdbot.Client, text string, opts *gotdbot.SendMessageOpts) (*gotdbot.Message, error) {
	o := gotdbot.SendMessageOpts{}
	if opts != nil {
		o = *opts
	}
	text, o.ParseMode = styleByMode(text, o.ParseMode)
	msg, err := m.ReplyText(c, text, &o)
	if err != nil {
		if clean, changed := StripCustomEmoji(text); changed {
			return m.ReplyText(c, clean, &o)
		}
	}
	return msg, err
}

// EditText edits a message using the styled message design.
func EditText(m *gotdbot.Message, c *gotdbot.Client, text string, opts *gotdbot.EditMessageTextOpts) (*gotdbot.Message, error) {
	o := gotdbot.EditMessageTextOpts{}
	if opts != nil {
		o = *opts
	}
	text, o.ParseMode = styleByMode(text, o.ParseMode)
	msg, err := m.EditText(c, text, &o)
	if err != nil {
		if clean, changed := StripCustomEmoji(text); changed {
			return m.EditText(c, clean, &o)
		}
	}
	return msg, err
}

// SendMessage sends a message using the styled message design.
func SendMessage(c *gotdbot.Client, chatID int64, text string, opts *gotdbot.SendMessageOpts) (*gotdbot.Message, error) {
	o := gotdbot.SendMessageOpts{}
	if opts != nil {
		o = *opts
	}
	text, o.ParseMode = styleByMode(text, o.ParseMode)
	msg, err := c.SendMessage(chatID, text, &o)
	if err != nil {
		if clean, changed := StripCustomEmoji(text); changed {
			return c.SendMessage(chatID, clean, &o)
		}
	}
	return msg, err
}

func clock(sec int) string {
	if sec < 0 {
		sec = 0
	}
	return fmt.Sprintf("%02d:%02d", sec/60, sec%60)
}

// ProgressText builds the progress line: 00:29 | ●────────── | -04:19
func ProgressText(pos, total int) string {
	const width = 10
	if total <= 0 {
		total = 1
	}
	if pos > total {
		pos = total
	}
	idx := pos * width / total
	bar := strings.Repeat("─", idx) + "●" + strings.Repeat("─", width-idx)
	return fmt.Sprintf("%s | %s | -%s", clock(pos), bar, clock(total-pos))
}

var _ = config.SupportGroup
