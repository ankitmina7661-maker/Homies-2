/*
 * Music Bot - Telegram Music Bot
 *  Copyright (c) 2025-2026 Ashok Shau
 *  Modified by Ankit (@ankit_x_x_1)
 *
 *  Licensed under GNU GPL v3
 */

package bot

import (
	"fmt"
	"html"
	"slices"
	"strings"
	"sync"
	"time"

	"musicbot/internal/cache"
	"musicbot/internal/calls"
	"musicbot/internal/db"
	"musicbot/internal/utils"

	td "github.com/AshokShau/gotdbot"
)

// vcLogCooldown stops the same user from flooding the chat when they
// rapidly join/leave the video chat.
const vcLogCooldown = 5 * time.Second

// vcLogDeleteAfter is how long a #JoinedVc / #LeftVc message stays in the chat.
const vcLogDeleteAfter = 10 * time.Second

var (
	vcLogMu   sync.Mutex
	vcLogLast = make(map[string]time.Time)
)

// registerVcLog connects the call layer (assistant accounts) with the bot
// client, so a message is sent whenever someone joins or leaves a video chat.
func registerVcLog(c *td.Client) {
	calls.SetVcParticipantHook(func(chatID, userID int64, joined bool) {
		vcLogNotify(c, chatID, userID, joined)
	})
}

// vcLogHandler handles /vclog on|off.
func vcLogHandler(c *td.Client, m *td.Message) error {
	if m.IsPrivate() {
		_, _ = utils.ReplyText(m, c, "This command can only be used in groups.", nil)
		return td.EndGroups
	}

	chatID := m.ChatId
	if err := cache.SettingsAccess(c, chatID, m.SenderID(), "main"); err != nil {
		_, _ = utils.ReplyText(m, c, err.Error(), nil)
		return td.EndGroups
	}

	switch strings.ToLower(strings.TrimSpace(Args(m))) {
	case "on", "enable":
		if err := db.Instance.SetVcLog(chatID, true); err != nil {
			_, _ = utils.ReplyText(m, c, "Failed to update the setting: "+html.EscapeString(err.Error()), &td.SendMessageOpts{ParseMode: "HTML"})
			return nil
		}
		_, _ = utils.ReplyText(m, c, "Video chat join/leave logs are now <b>enabled</b> for this chat.\n\nThese logs appear only while the assistant is in the video chat.", &td.SendMessageOpts{ParseMode: "HTML"})
	case "off", "disable":
		if err := db.Instance.SetVcLog(chatID, false); err != nil {
			_, _ = utils.ReplyText(m, c, "Failed to update the setting: "+html.EscapeString(err.Error()), &td.SendMessageOpts{ParseMode: "HTML"})
			return nil
		}
		_, _ = utils.ReplyText(m, c, "Video chat join/leave logs are now <b>disabled</b> for this chat.", &td.SendMessageOpts{ParseMode: "HTML"})
	default:
		state := "OFF"
		if db.Instance.GetVcLog(chatID) {
			state = "ON"
		}
		_, _ = utils.ReplyText(m, c, fmt.Sprintf("<b>VC Log</b>: %s\n\nUsage: <code>/vclog on</code> or <code>/vclog off</code>", state), &td.SendMessageOpts{ParseMode: "HTML"})
	}

	return nil
}

// vcLogAllowed returns false if the same event for the same user was already
// logged during the cooldown window.
func vcLogAllowed(chatID, userID int64, joined bool) bool {
	key := fmt.Sprintf("%d:%d:%t", chatID, userID, joined)
	now := time.Now()

	vcLogMu.Lock()
	defer vcLogMu.Unlock()

	if last, ok := vcLogLast[key]; ok && now.Sub(last) < vcLogCooldown {
		return false
	}
	vcLogLast[key] = now

	if len(vcLogLast) > 2000 {
		for k, t := range vcLogLast {
			if now.Sub(t) > time.Minute {
				delete(vcLogLast, k)
			}
		}
	}
	return true
}

// vcAuthStatus returns Owner / Admin / Auth User / Member.
func vcAuthStatus(c *td.Client, chatID, userID int64) string {
	if member, err := cache.GetUserAdmin(c, chatID, userID, false); err == nil && member != nil {
		switch member.Status.(type) {
		case *td.ChatMemberStatusCreator:
			return "Owner"
		case *td.ChatMemberStatusAdministrator:
			return "Admin"
		}
	}
	if slices.Contains(db.Instance.GetAuthUsers(chatID), userID) {
		return "Auth User"
	}
	return "Member"
}

// vcLink returns a link that opens the group's video chat. It is only
// available for groups that have a public username.
func vcLink(c *td.Client, chatID int64) string {
	sg, err := getSupergroup(c, chatID)
	if err != nil || sg == nil || sg.Usernames == nil || sg.Usernames.EditableUsername == "" {
		return ""
	}
	return "https://t.me/" + sg.Usernames.EditableUsername + "?videochat"
}

// vcLogNotify sends the #JoinedVc / #LeftVc message to the group.
func vcLogNotify(c *td.Client, chatID, userID int64, joined bool) {
	if chatID >= 0 || !db.Instance.GetVcLog(chatID) {
		return
	}
	if !vcLogAllowed(chatID, userID, joined) {
		return
	}

	name := "Unknown"
	if user, err := c.GetUser(userID); err == nil && user != nil {
		if n := strings.TrimSpace(user.FirstName); n != "" {
			name = n
		}
	}

	title := "#LeftVc"
	if joined {
		title = "#JoinedVc"
	}

	text := fmt.Sprintf(
		"<b>%s</b>\n<blockquote>ⓘ <b>User</b> - <a href=\"tg://user?id=%d\">%s</a>\nⓘ <b>UserID</b> - <code>%d</code>\nⓘ <b>Auth</b> - %s</blockquote>",
		title, userID, html.EscapeString(name), userID, vcAuthStatus(c, chatID, userID),
	)

	opts := &td.SendMessageOpts{
		ParseMode:             "HTML",
		DisableWebPagePreview: true,
	}

	if link := vcLink(c, chatID); link != "" {
		opts.ReplyMarkup = &td.ReplyMarkupInlineKeyboard{
			Rows: [][]td.InlineKeyboardButton{
				{
					{
						Text:  "JOIN VC",
						Type:  &td.InlineKeyboardButtonTypeUrl{Url: link},
						Style: td.ButtonStyleDefault{},
					},
				},
			},
		}
	}

	sent, err := c.SendMessage(chatID, text, opts)
	if err != nil {
		c.Logger.Warn("Failed to send VC log message", "chat_id", chatID, "error", err)
		return
	}

	if sent != nil {
		msgID := sent.Id
		go func() {
			time.Sleep(vcLogDeleteAfter)
			_ = c.DeleteMessages(chatID, []int64{msgID}, &td.DeleteMessagesOpts{Revoke: true})
		}()
	}
}
