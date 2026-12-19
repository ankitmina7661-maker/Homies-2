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
	"strconv"

	td "github.com/AshokShau/gotdbot"
)

func seekHandler(c *td.Client, m *td.Message) error {
	if !adminMode(c, m) {
		return td.EndGroups
	}
	chatID := m.ChatId

	if !cache.ChatCache.IsActive(chatID) {
		_, err := utils.ReplyText(m, c, "The bot is not streaming in the video chat.", nil)
		return err
	}

	playingSong := cache.ChatCache.GetPlayingTrack(chatID)
	if playingSong == nil {
		_, err := utils.ReplyText(m, c, "The bot is not streaming in the video chat.", nil)
		return err
	}

	args := Args(m)
	if args == "" {
		_, _ = utils.ReplyText(m, c, "<b>Usage:</b> /seek duration\n<b>Example:</b> <code>/seek 15</code>", replyOpts)
		return nil
	}

	seekTime, err := strconv.Atoi(args)
	if err != nil {
		_, _ = utils.ReplyText(m, c, "Invalid seek time provided. Please use a valid number of seconds.", nil)
		return nil
	}

	if seekTime < 10 {
		_, _ = utils.ReplyText(m, c, "Minimum seek time is 10 seconds.", nil)
		return nil
	}

	currDur, err := calls.Calls.PlayedTime(chatID)
	if err != nil {
		_, _ = utils.ReplyText(m, c, "Failed to fetch the duration of the ongoing stream.", nil)
		return nil
	}

	toSeek := int32(currDur) + int32(seekTime)
	if toSeek >= playingSong.Duration {
		_, _ = utils.ReplyText(m, c, fmt.Sprintf("You cannot seek beyond the track duration. Maximum allowed is %s.", utils.SecToMin(playingSong.Duration)), nil)
		return nil
	}

	if err = calls.Calls.SeekStream(c, chatID, seekTime); err != nil {
		_, _ = utils.ReplyText(m, c, fmt.Sprintf("An error occurred while seeking the track: %s", err.Error()), replyOpts)
		return nil
	}

	_, _ = messaging.Reply(c, m, fmt.Sprintf("<b>Stream skipped %s and started from %s seconds by</b> %s", utils.SecToMin(int32(seekTime)), utils.SecToMin(toSeek), firstName(c, m)), replyOpts)
	return nil
}
