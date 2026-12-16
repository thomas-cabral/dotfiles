# Normalize cached Antigravity CLI (agy) quota JSON into one row per active
# rate-limit bucket:
#   tag \t label \t used_percent \t reset_at_epoch \t sort_key
#
# Gemini buckets come first, ordered shortest window first (e.g. 5h -> weekly).
# Shared by the tmux and waybar widgets so both read the same shape.

def parse_epoch:
    if . == null or . == "" then null
    elif type == "number" then floor
    else (sub("\\.[0-9]+Z$"; "Z") | fromdateiso8601? // null)
    end;

def title_word:
    if . == "gpt" then "GPT"
    elif . == "agy" then "AGY"
    elif test("^[0-9]+[a-z]+$") then .
    elif length > 0 then (.[0:1] | ascii_upcase) + .[1:]
    else .
    end;

def pretty_label:
    (ascii_downcase | split("[-_]+"; "") | map(select(length > 0) | title_word) | join(" ")) as $base |
    if ($base | test("^(Gemini|AGY)( |$)")) then $base
    else "AGY \($base)"
    end;

def bucket_tag:
    if (ascii_downcase | startswith("gemini")) then "G"
    else "A"
    end;

def win_order($key; $v):
    ($key | ascii_downcase) as $k |
    if ($k | test("(5h|session|short)")) then 18000
    elif ($k | test("(daily|24h|1d)")) then 86400
    elif ($k | test("(weekly|7d)")) then 604800
    elif ($v.reset_in_seconds != null) then $v.reset_in_seconds
    else 9999999
    end;

(now | floor) as $now |
[
    (.quota // {})
    | to_entries[]
    | select(.value | type == "object")
    | select(.value.disabled != true)
    | select(.value.remaining_fraction != null)
    | (.value.reset_time | parse_epoch) as $reset
    | (if $reset != null and $reset <= $now then true else false end) as $expired
    | (if $expired then 0
       else (((1 - .value.remaining_fraction) * 100) | if . < 0 then 0 elif . > 100 then 100 else . end)
       end) as $pct
    | {
        is_other: (if (.key | ascii_downcase | startswith("gemini")) then 0 else 1 end),
        win: win_order(.key; .value),
        key: .key,
        tag: (.key | bucket_tag),
        label: (.key | pretty_label),
        pct: $pct,
        reset: (if $expired or $reset == null then 0 else $reset end)
      }
]
| sort_by(.is_other, .win, .key)
| .[]
| [ .tag, .label, .pct, .reset, .win ]
| @tsv
