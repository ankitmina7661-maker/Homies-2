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
	"fmt"
	"runtime"
	"time"

	td "github.com/AshokShau/gotdbot"
)

func pingHandler(c *td.Client, m *td.Message) error {
	deleteCmd(c, m)

	start := time.Now()

	msg, err := utils.ReplyText(m, c, "Pinging…", nil)
	if err != nil {
		return err
	}

	latency := time.Since(start).Milliseconds()
	uptime := getFormattedDuration(time.Since(startTime))

	response := fmt.Sprintf(
		"<b>"+utils.Emoji("sparkle", "📊")+" "+utils.SmallCaps("system performance metrics")+"</b>\n\n"+
			"<b>"+utils.SmallCaps("bot latency")+":</b> <code>%d ms</code>\n"+
			"<b>"+utils.SmallCaps("uptime")+":</b> <code>%s</code>\n"+
			"<b>"+utils.SmallCaps("go routines")+":</b> <code>%d</code>\n",
		latency, uptime, runtime.NumGoroutine(),
	)

	_, err = utils.EditText(msg, c, response, &td.EditMessageTextOpts{ParseMode: "HTML"})
	return err
}
