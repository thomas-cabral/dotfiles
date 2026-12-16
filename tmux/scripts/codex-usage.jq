# Normalize the Codex usage payload into one row per rate-limit window:
#   scoped \t label \t used_percent \t reset_at_epoch \t window_seconds
# Account-wide windows come first (shortest window first), then per-model ones.
# Shared by the tmux and waybar widgets so both read the same shape.

def wlabel:
    if . == null then "?"
    elif . <= 21600 then "\((. / 3600) | floor)h session"
    elif . == 604800 then "Weekly"
    else "\((. / 86400) | floor)d"
    end;

def row($label; $scoped):
    { scoped: $scoped, label: $label, pct: .used_percent,
      reset: (.reset_at // ""), win: (.limit_window_seconds // 0) };

[
    ( .rate_limit // {}
      | (.primary_window, .secondary_window)
      | select(. != null)
      | row(.limit_window_seconds | wlabel; 0) ),

    ( (.additional_rate_limits // [])[] as $a
      | $a.rate_limit.primary_window
      | select(. != null)
      | row($a.limit_name; 1) )
]
| sort_by(.scoped, .win)
| .[]
| [ .scoped, .label, .pct, .reset, .win ]
| @tsv
