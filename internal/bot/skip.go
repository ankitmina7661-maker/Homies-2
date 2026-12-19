/*
 * Music Bot - Telegram Music Bot
 *  Copyright (c) 2025-2026 Ashok Shau
 *  Modified by Ankit (@ankit_x_x_1)
 *
 *  Licensed under GNU GPL v3
 */

package bot

import (
	"musicbot/internal/utils"
	"musicbot/internal/cache"
	"musicbot/internal/calls"
	"musicbot/internal/messaging"

	td "github.com/AshokShau/gotdbot"
)

func skipHandler(c *td.Client, m *td.Message) error {
	if !adminMode(c, m) {
		return td.EndGroups
	}
	chatID := m.ChatId

	if !cache.ChatCache.IsActive(chatID) {
		_, _ = utils.ReplyText(m, c, "The bot is not streaming in the video chat.", nil)
		return nil
	}

	_ = calls.Calls.PlayNext(c, chatID, messaging.SilentCommand(m))
	return nil
}
