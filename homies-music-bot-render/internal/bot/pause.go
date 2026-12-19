/*
 * Music Bot - Telegram Music Bot
 *  Copyright (c) 2025-2026 Ashok Shau
 *  Modified by Ankit (@ankit_x_x_1)
 *
 *  Licensed under GNU GPL v3
 */

package bot

import (
	"musicbot/internal/cache"
	"musicbot/internal/calls"
	"musicbot/internal/messaging"
	"musicbot/internal/utils"
	"fmt"

	td "github.com/AshokShau/gotdbot"
)

func pauseHandler(c *td.Client, m *td.Message) error {
	if !adminMode(c, m) {
		return td.EndGroups
	}

	chatID := m.ChatId

	if !cache.ChatCache.IsActive(chatID) {
		_, _ = utils.ReplyText(m, c, "There is no active playback in the video chat.", nil)
		return nil
	}

	if _, err := calls.Calls.Pause(chatID); err != nil {
		_, _ = utils.ReplyText(m, c, fmt.Sprintf("Failed to pause the playback: %s", err.Error()), nil)
		return nil
	}

	_, err := messaging.Reply(c, m, fmt.Sprintf("Playback has been paused by %s.", firstName(c, m)), &td.SendMessageOpts{ReplyMarkup: utils.ControlButtons("pause")})
	return err
}

func resumeHandler(c *td.Client, m *td.Message) error {
	if !adminMode(c, m) {
		return td.EndGroups
	}

	chatID := m.ChatId

	if chatID > 0 {
		_, _ = utils.ReplyText(m, c, "This command can only be used in a supergroup.", nil)
		return nil
	}

	if !cache.ChatCache.IsActive(chatID) {
		_, _ = utils.ReplyText(m, c, "There is no active playback in the video chat.", nil)
		return nil
	}

	if _, err := calls.Calls.Resume(chatID); err != nil {
		_, _ = utils.ReplyText(m, c, fmt.Sprintf("Failed to resume the playback: %s", err.Error()), nil)
		return nil
	}

	_, err := messaging.Reply(c, m, fmt.Sprintf("Playback has been resumed by %s.", firstName(c, m)), &td.SendMessageOpts{ReplyMarkup: utils.ControlButtons("resume")})
	return err
}
