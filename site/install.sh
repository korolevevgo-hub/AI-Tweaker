#!/bin/sh
# AI Tweaker • macOS / Linux • https://github.com/korolevevgo-hub/AI-Tweaker
# The final line invokes main so a partial download cannot start installation.

fail() { printf 'AI Tweaker: %s\n' "$*" >&2; exit 1; }

usage() {
    cat <<'HELP'
AI Tweaker • choose one client or report
  codex | claude | droid | cursor | copilot | qwen | gigacode | gemini
  antigravity (agy) | kiro | vibe | openhands | devin | command-code
  kimi | vscode | mcp | opencode | opencode-v1 | kilo | zed | report
Options: --lang en|ru   --html NEW.html   --no-report   --dry-run   --bundle FILE.tar.gz
HELP
}

arguments() {
    target= lang= html= bundle= dry=no overview=yes
    if [ "$#" -eq 0 ]; then usage; exit 0; fi
    while [ "$#" -gt 0 ]; do
        case "$1" in
            -h|--help) usage; exit 0 ;;
            --dry-run) dry=yes ;;
            --no-report) overview=no ;;
            --lang|--html|--bundle)
                [ "$#" -ge 2 ] && [ -n "$2" ] || fail "Missing value for $1."
                case "$1" in
                    --lang) case "$2" in en|ru) lang=$2 ;; *) fail 'Use --lang en or --lang ru.' ;; esac ;;
                    --html) case "$2" in *.[Hh][Tt][Mm]|*.[Hh][Tt][Mm][Ll]) html=$2 ;; *) fail 'Choose a new .html file.' ;; esac ;;
                    --bundle) bundle=$2 ;;
                esac
                shift ;;
            -*) fail "Unknown option $1. See --help." ;;
            *) [ -z "$target" ] || fail 'Choose only one client.'; target=$1 ;;
        esac
        shift
    done
    if [ "$target" = agy ]; then target=antigravity; fi
    if [ "$overview" = no ] && { [ "$target" = report ] || [ -n "$html$lang" ]; }; then
        fail '--no-report cannot be combined with report, --lang or --html.'
    fi
}

platform() {
    case "$(uname -s)-$(uname -m)" in
        Darwin-arm64)
            host=darwin-arm64
            digest=87c7d3e25cb23318afd3d9f77dea53fba4bef16d3c6646bf4d805db76513f68e ;;
        Darwin-x86_64)
            host=darwin-x86_64
            digest=b0b034b692c112c00578ee961a4b98133b760f77274c1e100d177eb4dab8d4c8 ;;
        Linux-x86_64)
            host=linux-x86_64
            digest=88e6c17a91de1604700940221ed66568fbfa2e860af6f8968dc3696427c21f99 ;;
        *) fail 'No build for this OS and CPU. See the manual build guide in extensions/INSTALL.md.' ;;
    esac
    url="https://github.com/korolevevgo-hub/AI-Tweaker/releases/download/plugins-v$version/ai-tweaker-plugins-$version-$host.tar.gz"
}

layout() {
    format=agent-plugin name=ai-tweaker inside= client= config=
    base=".local/share/ai-tweaker/plugins/$version"
    directory="$base/$target"
    case "$target" in
        codex) format=codex; client=codex; name=ai-tweaker-codex; inside=/plugins/ai-tweaker ;;
        claude|droid) format=claude; client=$target; name=$market; inside=/plugins/ai-tweaker ;;
        qwen|gigacode|gemini) format=$target; client=$target ;;
        copilot|devin) client=$target ;;
        antigravity) format=antigravity; client=agy ;;
        kiro) client=kiro-cli ;;
        command-code) client=cmd ;;
        cursor) format=cursor; directory=.cursor/plugins/local ;;
        vibe) directory=.vibe/plugins ;;
        openhands) directory=.agents/plugins ;;
        kimi) format=kimi ;;
        mcp|opencode|opencode-v1|kilo|zed) config=$target; directory="$base/mcp" ;;
        vscode|report) ;;
        *) fail 'Choose a supported client or report. See --help.' ;;
    esac
    root="$HOME/$directory/$name"
}

# Use system tools for setup. Only the chosen CLI needs the user's PATH.
# Exclude project-local npm bins and relative search directories.
find_client() {
    cli= client_path=
    saved_ifs=$IFS
    IFS=:
    for dir in $original_path; do
        case "$dir" in */node_modules/.bin|*/node_modules/.bin/) continue ;; /*) ;; *) continue ;; esac
        if [ -z "$client_path" ]; then client_path=$dir; else client_path="$client_path:$dir"; fi
        if [ -z "$cli" ] && [ -f "$dir/$client" ] && [ -x "$dir/$client" ]; then cli="$dir/$client"; fi
    done
    IFS=$saved_ifs
    [ -n "$cli" ] || fail "Could not find $client on PATH. Install it first, or choose report."
}

# A piped script consumes stdin. Give interactive clients their own terminal,
# never the remainder of the script, and never auto-accept a trust prompt.
ask_client() (
    cd "$work"
    if ( : </dev/tty ) 2>/dev/null; then
        PATH=$client_path "$cli" "$@" </dev/tty
    else
        PATH=$client_path "$cli" "$@" </dev/null
    fi
)
list_client() (
    cd "$work"
    PATH=$client_path NO_COLOR=1 "$cli" "$@" </dev/null
)

check_marketplace() {
    list_client plugin marketplace list > "$work/markets"
    existing=$(awk '$1 == "ai-tweaker-local" { sub(/^[[:space:]]*[^[:space:]]+[[:space:]]+/, ""); print }' "$work/markets")
    if [ -n "$existing" ] && [ "$existing" != "$root" ]; then
        fail 'A different ai-tweaker-local marketplace is registered. Review it in Codex before switching, or choose report.'
    fi
}

fetch_archive() {
    archive="$work/bundle.tar.gz"
    if [ -n "$bundle" ]; then
        [ -f "$bundle" ] && [ ! -L "$bundle" ] || fail 'Expected a local plugin bundle.'
        size=$(wc -c < "$bundle")
        [ "$size" -le 134217728 ] || fail 'Bundle size limit exceeded.'
        cat < "$bundle" > "$archive"
    else
        printf 'AI Tweaker %s · downloading %s…\n' "$version" "$host" >&2
        curl -q --proto '=https' --proto-redir '=https' -fsSL --retry 2 --max-time 180 --max-filesize 134217728 -o "$archive" "$url"
    fi
    if command -v sha256sum >/dev/null 2>&1; then
        actual=$(sha256sum < "$archive")
    else
        actual=$(shasum -a 256 < "$archive")
    fi
    [ "${actual%% *}" = "$digest" ] || fail 'SHA-256 mismatch. Stopped before extracting the plugin.'
    if [ "$target" = report ]; then
        tar -xzf "$archive" -C "$work" bin
    else
        tar -xzf "$archive" -C "$work" bin "clients/$format"
    fi
    binary="$work/bin/ai-tweaker-mcp"
    [ -x "$binary" ] || fail 'The MCP executable is unavailable.'
}

stage() {
    parent=$HOME
    saved_ifs=$IFS
    IFS=/
    for part in $directory; do
        parent="$parent/$part"
        [ ! -L "$parent" ] || fail "Refusing to install through a link: $parent"
        if [ ! -d "$parent" ]; then mkdir "$parent"; fi
    done
    IFS=$saved_ifs
    source_dir="$work/clients/$format/$name"
    cp -R "$work/bin" "$source_dir$inside/bin"
    if [ -e "$root" ] || [ -L "$root" ]; then
        [ -d "$root" ] && [ ! -L "$root" ] || fail "Existing file or link left untouched: $root"
        special=$(find "$root" ! -type f ! -type d -print)
        [ -z "$special" ] && [ -x "$root$inside/bin/ai-tweaker-mcp" ] &&
            diff -qr "$source_dir" "$root" >/dev/null || fail "Existing files differ. Left them untouched: $root"
        return
    fi
    # Stage on the destination filesystem. Never merge with an existing folder.
    staging=$(mktemp -d "$parent/.ai-tweaker-setup.XXXXXXXX")
    cp -R "$source_dir" "$staging/$name"
    mv -n "$staging/$name" "$parent/"
    [ ! -d "$staging/$name" ] || fail "Destination changed during setup: $root"
}

register() {
    next='Restart your client and check its plugin list.'
    case "$target" in
        codex)
            ask_client plugin marketplace add "$root"
            ask_client plugin add "$plugin"
            list_client plugin list --marketplace "$market" > "$work/list"
            awk -v id="$plugin" -v version="$version" '
                $1==id && $2=="installed," && $3=="enabled" && $4==version {ok=1}
                END {exit !ok}' "$work/list" || fail 'Codex did not confirm an enabled AI Tweaker plugin.' ;;
        claude|copilot|droid)
            ask_client plugin marketplace add "$root"
            if [ "$target" = droid ]; then ask_client plugin install "$plugin" --scope user
            else ask_client plugin install "$plugin"; fi ;;
        gemini|qwen|gigacode)
            if [ "$target" = gemini ]; then ask_client extensions validate "$root"; fi
            ask_client extensions install "$root"
            list_client extensions list > "$work/list"
            awk -v label="ai-tweaker ($version)" '
                {gsub(/\033\[[0-9;]*m/, ""); sub(/^[[:space:]]*(✓[[:space:]]*)?/, ""); sub(/[[:space:]]+$/, "")}
                $0==label {ok=1} END {exit !ok}' "$work/list" || fail 'Check the extension version and approval prompts in your client.' ;;
        antigravity) ask_client plugin validate "$root"; ask_client plugin install "$root" ;;
        kiro) ask_client powers install "$root" ;;
        devin) ask_client plugins install --local "$root" ;;
        command-code) ask_client plugins add "$root" ;;
        cursor) next='Run Developer: Reload Window.' ;;
        vibe) next='Run /reload-plugins.' ;;
        openhands) ;;
        kimi) printf 'In Kimi Code run /plugins install %s\n' "$root"; return ;;
        vscode) printf 'VS Code → Chat: Install Plugin from Source → %s\n' "$root"; return ;;
        *) printf 'Merge this private entry into the client’s MCP settings. Keep the existing servers.\n'
           "$root/bin/ai-tweaker-mcp" --config "$config"; return ;;
    esac
    printf 'AI Tweaker · %s · %s installed. %s\n' "$target" "$version" "$next"
}

# Decode the two strings in the verified 0.4.0 binary's fixed --format bundle
# output. ASCII JSON uses BMP escapes for the report's English/Russian labels.
# Keep both views from one scan without depending on jq or a language runtime.
unpack_report() {
    LC_ALL=C awk -v text="$work/summary" -v page="$work/page" '
        function decode(s,    i,c,n,j,d,out) {
            for (i=1; i<=length(s); i++) {
                c=substr(s,i,1)
                if (c=="\\") {
                    c=substr(s,++i,1)
                    if (c=="n") c="\n"
                    else if (c=="r") c="\r"
                    else if (c=="t") c="\t"
                    else if (c=="u") {
                        n=0
                        for(j=0;j<4;j++) {
                            d=index("0123456789abcdef",tolower(substr(s,++i,1)))-1
                            if(d<0) exit 1
                            n=n*16+d
                        }
                        if(n<128) c=sprintf("%c",n)
                        else if(n<2048) c=sprintf("%c%c",192+int(n/64),128+n%64)
                        else c=sprintf("%c%c%c",224+int(n/4096),128+int(n/64)%64,128+n%64)
                    } else if(c!="\\" && c!="\"") exit 1
                }
                out=out c
            }
            return out
        }
        NR==1 && substr($0,1,10)=="{\"text\": \"" && substr($0,length($0)-1)=="\"}" {
            sep="\", \"html\": \""
            k=index($0,sep)
            if(!k) exit 1
            print decode(substr($0,11,k-11)) > text
            print decode(substr($0,k+length(sep),length($0)-k-length(sep)-1)) > page
            ok=1
        }
        END {if(!ok || NR!=1) exit 1}
    ' "$work/views.json" || fail 'Could not read the generated report.'
}

show_report() {
    set -- --report overview
    if [ -n "$lang" ]; then set -- "$@" --lang "$lang"; fi
    if [ -z "$html" ]; then "$binary" "$@"; return; fi
    "$binary" "$@" --format bundle > "$work/views.json"
    unpack_report
    cat "$work/summary"
    (set -C; cat "$work/page" > "$html") || fail 'Could not create the new HTML file.'
    printf 'HTML · %s\n' "$html"
}

cleanup() {
    if [ -n "$staging" ]; then rm -rf "$staging"; fi
    if [ -n "$work" ]; then rm -rf "$work"; fi
}

main() {
    set -efu
    umask 077
    original_path=$PATH
    PATH=/usr/bin:/bin
    export PATH
    unset CDPATH TAR_OPTIONS
    version=0.4.0
    market=ai-tweaker-local
    plugin=ai-tweaker@$market
    arguments "$@"
    platform
    case "$HOME" in /*) ;; *) fail 'Expected an absolute home directory.' ;; esac
    layout
    if [ "$dry" = yes ]; then
        printf 'Dry run · SHA-256 %s\n%s\n' "$digest" "${bundle:-$url}"
        if [ "$target" != report ]; then printf '%s → %s\n' "$target" "$root"; fi
        if [ "$overview" = yes ]; then printf 'Local overview %s\n' "$html"; fi
        exit 0
    fi
    if [ -n "$html" ]; then
        case "$html" in /*) ;; *) html="$PWD/$html" ;; esac
        [ ! -e "$html" ] && [ ! -L "$html" ] && [ -d "${html%/*}" ] || fail 'Choose a new HTML filename in an existing directory.'
    fi
    if [ -n "$client" ]; then find_client; fi
    staging= work=
    trap cleanup EXIT
    trap 'exit 1' HUP INT TERM
    work=$(mktemp -d /tmp/ai-tweaker.XXXXXXXX)
    if [ "$target" = codex ]; then check_marketplace; fi
    fetch_archive
    if [ "$target" != report ]; then stage; register; fi
    if [ "$overview" = yes ]; then show_report; fi
}

main "$@"
