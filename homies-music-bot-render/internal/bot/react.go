package bot

import (
	td "github.com/AshokShau/gotdbot"
)

// reactToCommand is a placeholder: auto-reactions are switched off until the exact
// reaction API of the Telegram library is confirmed, so the build can never break here.
func reactToCommand(c *td.Client, m *td.Message) {}

// onCmd registers a command handler (and calls reactToCommand for the command message).
func onCmd(c *td.Client, name string, handler func(*td.Client, *td.Message) error) {
	c.OnCommand(name, func(cl *td.Client, m *td.Message) error {
		go reactToCommand(cl, m)
		return handler(cl, m)
	})
}
