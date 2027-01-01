"""Why a match, its demo or Valve's list did not come: the cause and what to do about it, in the player's words.

24/12, two reports of the closed alpha: "Up to date" said while Steam was closed, so nothing had been checked (29/10),
and "the demo may have expired at Valve" answered to any refused share code, whatever had failed (15/12). Each failure
now carries its cause, one of these keys, from where it happens (matchlist, steamlink, the downloads) to the page.
The sentences stand on their own and fit one match or several, yours or a teammate's.
"""
from wily.core import i18n
from wily.core.i18n import N_

SAY = {
    # Steam on this PC, and Valve through it (matchlist.py)
    "closed": N_("Steam is closed on this PC: open it, sign in, then try again."),
    "refused": N_("Steam is open but doesn't answer Wily: check that you're signed in, or restart Steam (not as administrator), then try again."),
    "offline": N_("Steam isn't connected to its servers: check your internet connection and that Steam isn't in offline mode, then try again."),
    "cs2": N_("CS2 is open, and Valve only answers Wily while it's closed: close it, then try again."),
    "silent": N_("Valve didn't answer. If CS2 is open somewhere else with your account (another PC, GeForce Now), close it there, then try again in a few minutes."),
    "tool": N_("The small tool Wily uses to ask Steam is missing or blocked, often by the antivirus: allow Wily's folder in it, then try again."),
    "download": N_("Wily couldn't download the small tool it uses to ask Steam: check your internet connection, then try again."),
    "stopped": N_("The small tool Wily uses to ask Steam stopped before the answer: restart Steam, then try again."),
    "other": N_("Steam on this PC is signed in to another account: sign in to this profile's account, then try again. Or save this profile's history code in Settings."),
    # the match history of the Steam site (steamlink.py)
    "hcode": N_("Steam refuses the history code: create a new one on Steam's help page, signed in to this profile's account, then save it in Wily."),
    "hstart": N_("Steam doesn't recognize the match this history starts from: save in Wily the code of a recent match played by this account."),
    "hkey": N_("Steam refuses your Steam API key: check it on steamcommunity.com/dev/apikey, then save the right one in Settings."),
    "hsilent": N_("Steam's match history didn't answer: try again in a few minutes."),
    "hquota": N_("Wily's site has already asked Steam a lot today: try again tomorrow, or save your own Steam API key in Settings."),
    # a player's page on the Steam site (leetify.resolve_steamid)
    "web": N_("Steam's website didn't answer: check your internet connection, then try again."),
    # a share code
    "badcode": N_("This isn't a match code: copy it again in CS2 (Watch → Your Matches → share)."),
    "unknown": N_("Valve knows nothing about this match: the code is wrong, or the match is too old. If it has just ended, try again in a few minutes."),
    # a demo
    "soon": N_("The demo isn't online yet: Valve adds it a few minutes after the match ends, sometimes later. Try again in a while."),
    "gone": N_("Valve has deleted the demo: it only keeps them for about a month."),
    "nodemo": N_("Valve doesn't have the demo."),
    "vsite": N_("Valve's demo server didn't give the demo: try again later."),
    "cut": N_("The demo's download was cut: check your internet connection, then try again."),
    "short": N_("The demo stops before the end of the match. If its download was cut, download it again."),
    "disk": N_("There's no room left on the disk for the demo: free some space, then try again."),
    "away": N_("The demo is in an archive folder this PC can't reach right now (Google Drive, external disk): open it, then try again."),
    "nofile": N_("The demo is no longer on this PC: import it again."),
    "unread": N_("The demo is downloaded, but this version of Wily can't read it. Wily will try again by itself after an update."),
    # nothing at all
    "none": N_("Valve has no recent match on this account: play one in Premier, Competitive or Wingman, then update your matches."),
}
# Steam itself doesn't answer, whatever it is asked: the next question would get the same, it isn't asked
WIDE = frozenset(("closed", "refused", "offline", "cs2", "tool", "download"))
# no answer from Valve, so nothing is known about the match (unlike "unknown": Valve answered)
MUTE = WIDE | {"silent", "stopped"}
# asking again can work, now or a little later
RETRY = MUTE | {"other", "hsilent", "web", "unknown", "soon", "vsite", "cut", "disk", "away"}


def say(cause):
    return i18n.tr(SAY.get(cause) or SAY["stopped"])


def of(e):
    """The cause an exception carries: matchlist.NoAnswer, steamlink.SteamError. Anything else: the tool stopped."""
    c = getattr(e, "cause", None)
    return c if c in SAY else "stopped"
