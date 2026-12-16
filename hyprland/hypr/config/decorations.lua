-- ┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
-- ┃                    Decorations Configuration                ┃
-- ┗━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┛

hl.config({
    decoration = {
        active_opacity = 1,
        rounding       = 4,

        blur = {
            size   = 15,
            passes = 2, -- more passes = more resource intensive.
            xray   = true,
        },

        shadow = {
            enabled = false,
        },
    },
})
