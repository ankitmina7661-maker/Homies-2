package assets

import _ "embed"

// DefaultPFP is the image used on /start when the user has no profile photo.
//
//go:embed default_pfp.jpg
var DefaultPFP []byte

// FontBold is the font used to draw text on the now-playing banner.
//
//go:embed font.ttf
var FontBold []byte
