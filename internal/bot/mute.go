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

func muteHandler(c *td.Client, m *td.Message) error {
	if !adminMode(c, m) {
		return td.EndGroups
	}

	if args := Args(m); args != "" {
		return td.EndGroups
	}

	chatID := m.ChatId
	if !cache.ChatCache.IsActive(chatID) {
		_, err := utils.ReplyText(m, c, "There is no active playback in the video chat.", nil)
		return err
	}

	if _, err := calls.Calls.Mute(chatID); err != nil {
		_, err = utils.ReplyText(m, c, fmt.Sprintf("Failed to mute the playback: %s", err.Error()), nil)
		return err
	}

	_, err := messaging.Reply(c, m, fmt.Sprintf("Playback has been muted by %s.", firstName(c, m)), &td.SendMessageOpts{ReplyMarkup: utils.ControlButtons("mute")})
	return err
}

func unmuteHandler(c *td.Client, m *td.Message) error {
	if !adminMode(c, m) {
		return td.EndGroups
	}

	if args := Args(m); args != "" {
		return td.EndGroups
	}

	chatID := m.ChatId
	if !cache.ChatCache.IsActive(chatID) {
		_, err := utils.ReplyText(m, c, "There is no active playback in the video chat.", nil)
		return err
	}

	if _, err := calls.Calls.Unmute(chatID); err != nil {
		_, err = utils.ReplyText(m, c, fmt.Sprintf("Failed to unmute the playback: %s", err.Error()), nil)
		return err
	}

	_, err := messaging.Reply(c, m, fmt.Sprintf("Playback has been unmuted by %s.", firstName(c, m)), &td.SendMessageOpts{ReplyMarkup: utils.ControlButtons("unmute")})
	return err
}
