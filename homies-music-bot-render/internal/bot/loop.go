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
	"musicbot/internal/messaging"
	"fmt"
	"strconv"

	td "github.com/AshokShau/gotdbot"
)

func loopHandler(c *td.Client, m *td.Message) error {
	if !adminMode(c, m) {
		return td.EndGroups
	}

	chatID := m.ChatId

	if !cache.ChatCache.IsActive(chatID) {
		_, err := utils.ReplyText(m, c, "There is no active playback in the video chat.", nil)
		return err
	}

	args := Args(m)
	if args == "" {
		_, err := utils.ReplyText(m, c, "<b>Loop Control</b>\n\n<b>Usage:</b> <code>/loop [count]</code>\n0 to disable looping\n1-10 to set the number of repeats", &td.SendMessageOpts{ParseMode: "HTML"})
		return err
	}

	argsInt, err := strconv.Atoi(args)
	if err != nil {
		_, _ = utils.ReplyText(m, c, "Invalid loop value. Please provide a number between 0 and 10.", nil)
		return nil
	}

	if argsInt < 0 || argsInt > 10 {
		_, err = utils.ReplyText(m, c, "Loop count must be between 0 and 10.", nil)
		return err
	}

	cache.ChatCache.SetLoopCount(chatID, argsInt)

	var action string
	if argsInt == 0 {
		action = "Looping has been disabled"
	} else {
		action = fmt.Sprintf("Looping has been set to %d time(s)", argsInt)
	}

	_, err = messaging.Reply(c, m, fmt.Sprintf("%s.\nChanged by: %s", action, firstName(c, m)), nil)
	return err
}
