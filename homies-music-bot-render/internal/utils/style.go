package utils

import (
	"fmt"
	"html"
	"os"
	"regexp"
	"strings"

	"musicbot/internal/config"
)

var smallCapsMap = map[rune]rune{
	'a': 'ᴀ', 'b': 'ʙ', 'c': 'ᴄ', 'd': 'ᴅ', 'e': 'ᴇ', 'f': 'ꜰ', 'g': 'ɢ', 'h': 'ʜ', 'i': 'ɪ',
	'j': 'ᴊ', 'k': 'ᴋ', 'l': 'ʟ', 'm': 'ᴍ', 'n': 'ɴ', 'o': 'ᴏ', 'p': 'ᴘ', 'q': 'ǫ', 'r': 'ʀ',
	's': 'ꜱ', 't': 'ᴛ', 'u': 'ᴜ', 'v': 'ᴠ', 'w': 'ᴡ', 'y': 'ʏ', 'z': 'ᴢ',
}

// SmallCaps converts plain text to small-caps style text. Do not pass HTML to it.
func SmallCaps(s string) string {
	var b strings.Builder
	for _, r := range strings.ToLower(s) {
		if m, ok := smallCapsMap[r]; ok {
			b.WriteRune(m)
		} else {
			b.WriteRune(r)
		}
	}
	return b.String()
}

// Emoji returns a premium (custom) emoji when the matching EMOJI_<NAME> environment
// variable holds a custom emoji ID. Otherwise it returns the normal fallback emoji.
func Emoji(name, fallback string) string {
	id := strings.TrimSpace(os.Getenv("EMOJI_" + strings.ToUpper(name)))
	if id == "" || strings.Trim(id, "0123456789") != "" {
		// Empty or not a numeric custom emoji ID: use the normal emoji.
		return fallback
	}
	return fmt.Sprintf(`<tg-emoji emoji-id="%s">%s</tg-emoji>`, html.EscapeString(id), fallback)
}

// Quote wraps text in an HTML block quote.
func Quote(s string) string {
	return "<blockquote>" + s + "</blockquote>"
}

// StartCaption builds the /start message (HTML) in the quote-box style.
func StartCaption(botName, userName string) string {
	first := Quote(
		Emoji("sparkle", "✨") + " " + SmallCaps("hey baby") + "\n" +
			SmallCaps("your vibes seem so fine today") + " - <b>" + html.EscapeString(userName) + "</b>",
	)
	second := Quote(
		Emoji("clover", "🍀") + " " + SmallCaps("this is") + " <b>" + html.EscapeString(botName) + "</b>\n" +
			"➜ " + SmallCaps("magical music • silent feel • smooth playback") + "\n" +
			SmallCaps("for guidance, tap on help and fly with me"),
	)
	links := Quote(
		"!⊶•! " + SmallCaps("support") + " ---> ⌜ " + linkHTML(config.SupportGroup) + " ⌟\n" +
			"!⊶•! " + SmallCaps("updates") + " ---> ⌜ " + linkHTML(config.SupportChannel) + " ⌟",
	)
	return first + "\n" + second + "\n" + links
}

// linkHTML turns a URL into a short clickable link.
func linkHTML(u string) string {
	label := strings.TrimPrefix(strings.TrimPrefix(u, "https://"), "http://")
	return `<a href="` + html.EscapeString(u) + `">` + html.EscapeString(label) + `</a>`
}

// capSmall makes small-caps text that keeps a normal capital first letter.
func capSmall(s string) string {
	r := []rune(s)
	if len(r) == 0 {
		return s
	}
	return strings.ToUpper(string(r[:1])) + SmallCaps(string(r[1:]))
}

// shortTitle cuts a title to at most max characters.
func shortTitle(s string, max int) string {
	r := []rune(strings.TrimSpace(s))
	if len(r) <= max {
		return string(r)
	}
	return strings.TrimSpace(string(r[:max]))
}

// NowPlayingCaption builds the "sound engaged" caption (HTML) in the quote-box style.
func NowPlayingCaption(duration, title, link, user string) string {
	first := Quote(
		Emoji("sparkle", "✨") + " " + capSmall("sound") + " Ɛ" + SmallCaps("ngaged") + " ┃ " + html.EscapeString(duration) + " ◤",
	)

	titleHTML := html.EscapeString(shortTitle(title, 25))
	if strings.TrimSpace(link) != "" {
		titleHTML = `<a href="` + html.EscapeString(link) + `">` + titleHTML + `</a>`
	}

	second := Quote(
		Emoji("clover", "🍀") + " " + capSmall("title") + " : " + titleHTML + "\n" +
			Emoji("clover", "🍀") + " " + capSmall("played") + " " + capSmall("by") + " : ⌜ " + html.EscapeString(user) + " ⌟",
	)
	return first + "\n" + second
}

var customEmojiRe = regexp.MustCompile(`(?s)<tg-emoji[^>]*>(.*?)</tg-emoji>`)

// StripCustomEmoji replaces premium (custom) emoji tags with their normal emoji.
// The bool tells whether anything was replaced.
func StripCustomEmoji(s string) (string, bool) {
	if !strings.Contains(s, "<tg-emoji") {
		return s, false
	}
	return customEmojiRe.ReplaceAllString(s, "$1"), true
}
