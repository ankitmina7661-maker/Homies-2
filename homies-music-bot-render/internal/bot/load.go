/*
 * Music Bot - Telegram Music Bot
 *  Copyright (c) 2025-2026 Ashok Shau
 *  Modified by Ankit (@ankit_x_x_1)
 *
 *  Licensed under GNU GPL v3
 */

package bot

import (
	"musicbot/internal/messaging"
	"time"

	"github.com/AshokShau/gotdbot"
	"github.com/AshokShau/gotdbot/filters/callbackquery"
)

var startTime = time.Now()

func LoadModules(c *gotdbot.Client, cancelCleanup func(int64)) {
	register := func(name string, handler func(*gotdbot.Client, *gotdbot.Message) error) {
		onCmd(c, name, handler)
		if messaging.SupportsSilence(name) {
			onCmd(c, "s"+name, handler)
		}
	}
	onCmd(c, "reload", reloadAdminCacheHandler)
	onCmd(c, "join", joinHandler)
	onCmd(c, "link", joinHandler)
	onCmd(c, "authList", authListHandler)
	onCmd(c, "auths", authListHandler)
	onCmd(c, "auth", addAuthHandler)
	onCmd(c, "addAuth", addAuthHandler)
	onCmd(c, "removeAuth", removeAuthHandler)
	onCmd(c, "rmAuth", removeAuthHandler)
	onCmd(c, "mbroadcast", broadcastHandler)
	onCmd(c, "mgcast", broadcastHandler)
	onCmd(c, "stop_gcast", cancelBroadcastHandler)
	onCmd(c, "stop_broadcast", cancelBroadcastHandler)
	onCmd(c, "av", activeVcHandler)
	onCmd(c, "active_vc", activeVcHandler)
	onCmd(c, "clearass", clearAssistantsHandler)
	onCmd(c, "clearAssistants", clearAssistantsHandler)
	onCmd(c, "leaveAll", leaveAllHandler)
	onCmd(c, "logger", loggerHandler)
	onCmd(c, "privacy", privacyHandler)
	onCmd(c, "autoplay", autoplayHandler)
	onCmd(c, "vclog", vcLogHandler)
	registerVcLog(c)
	register("loop", loopHandler)
	register("pause", pauseHandler)
	register("resume", resumeHandler)
	onCmd(c, "cplist", createPlaylistHandler)
	onCmd(c, "createplaylist", createPlaylistHandler)
	onCmd(c, "deleteplaylist", deletePlaylistHandler)
	register("queue", queueHandler)
	register("seek", seekHandler)
	onCmd(c, "sh", shellCommand)
	register("skip", skipHandler)
	onCmd(c, "mstop", stopHandler)
	register("end", stopHandler)
	onCmd(c, "ping", pingHandler)
	register("mix", mixHandler)
	register("play", playHandler)
	register("p", playHandler)
	register("fplay", fPlayHandler)
	register("fp", fPlayHandler)
	register("vplay", vPlayHandler)
	register("v", vPlayHandler)
	register("fvplay", fVPlayHandler)
	register("fvp", fVPlayHandler)
	register("remove", removeHandler)
	register("vmute", muteHandler)
	register("vunmute", unmuteHandler)
	onCmd(c, "msettings", settingsHandler)
	onCmd(c, "addtoplaylist", addToPlaylistHandler)
	onCmd(c, "addtoplist", addToPlaylistHandler)
	onCmd(c, "removefromplaylist", removeFromPlaylistHandler)
	onCmd(c, "rmplist", removeFromPlaylistHandler)
	onCmd(c, "plistinfo", playlistInfoHandler)
	onCmd(c, "playlistinfo", playlistInfoHandler)
	onCmd(c, "myplaylists", myPlaylistsHandler)
	onCmd(c, "myplist", myPlaylistsHandler)
	onCmd(c, "mstats", statsHandler)

	c.OnUpdateNewCallbackQuery(playCallbackHandler, callbackquery.Prefix("play_"))
	c.OnUpdateNewCallbackQuery(vcPlayHandler, callbackquery.Prefix("vcplay_"))
	c.OnUpdateNewCallbackQuery(func(client *gotdbot.Client, cb *gotdbot.UpdateNewCallbackQuery) error {
		return settingsCallbackHandler(client, cb, cancelCleanup)
	}, callbackquery.Prefix("settings_"))
	c.OnUpdateNewCallbackQuery(autoplayCallbackHandler, callbackquery.Equal("autoplay_toggle"))

	c.OnUpdateChatMember(handleParticipant, nil)
	c.OnUpdateNewChat(handleNewChat, nil)
	c.OnUpdateNewMessage(handleVoiceChatMessage, nil)

	c.Logger.Debug("Handlers loaded successfully")
}
