// Every player of a live drill, tick by tick, to a file (29/10, the user: "tu vas record ce que tu proposes sur la gestion
// des bots, et tu vas comparer la gestion de tes bots au comportement de vrais joueurs dans de vraies parties"): his game's
// own demo holds no bot (none in its players' table), so the plugin writes them: css_botrec <name> to coach/botrec/<name>.csv,
// css_botrec stop. A line a player a tick: tick, slot, steamid (0: a bot), team, x, y, z, yaw, pitch, flags, ducked,
// spotted, walking; a shot: "F", tick, slot, weapon. tools/bot_vs_real.py reads it as it reads a real match's demo.
using System.Globalization;
using System.Text;
using CounterStrikeSharp.API;
using CounterStrikeSharp.API.Core;

namespace CoachReplay;

public partial class CoachReplay
{
    // its lines kept here and written off the game's thread, 10 s of them at a time (10/11, round 26: a file written to on
    // the game's thread a dozen times a second and flushed each 10 s; the server's frames of 0.2 to 1.4 s in the defenses, a
    // quarter of them with nothing else going on, on a busy disk)
    StringBuilder? botRec;
    string? botRecFile;

    void BotRecFlush()
    {
        if (botRec == null || botRecFile == null || botRec.Length == 0) return;
        var chunk = botRec.ToString();
        var file = botRecFile;
        botRec.Clear();
        void Write() { try { File.AppendAllText(file, chunk); } catch (Exception) { } }
        if (!Io(Write)) Write();
    }

    void BotRecLoad()
    {
        AddCommand("css_botrec", "every player of a live drill to coach/botrec/<name>.csv: css_botrec <name>|stop", (p, c) =>
        {
            if (p != null) return;
            BotRecFlush(); botRec = null; botRecFile = null;
            var name = c.GetArg(1);
            if (string.IsNullOrWhiteSpace(name) || name == "stop" || name.Contains('/') || name.Contains('\\') || name.Contains("..")) { Log("botrec: off"); return; }
            var d = Path.Combine(Dir, "botrec");
            var file = Path.Combine(d, name + ".csv");
            // the file anew with its header, off the game's thread too: the same queue as its lines, so before them
            void Start()
            {
                try { Directory.CreateDirectory(d); File.WriteAllText(file, "tick,slot,steamid,team,x,y,z,yaw,pitch,flags,ducked,spotted,walking,duck,duckbits,duckspeed" + Environment.NewLine); }
                catch (Exception) { }
            }
            if (!Io(Start)) Start();
            botRecFile = file;
            botRec = new StringBuilder(1 << 16);
            Log("botrec: {n}", name);
        });
        RegisterEventHandler<EventWeaponFire>((e, _) =>
        {
            if (botRec != null && phase == "live" && e.Userid is { IsValid: true } u)
                botRec.AppendLine($"F,{Server.TickCount},{u.Slot},{e.Weapon}");
            return HookResult.Continue;
        });
    }

    void BotRecTick()
    {
        if (botRec == null || phase != "live") return;
        var ic = CultureInfo.InvariantCulture;
        foreach (var pl in Utilities.GetPlayers())
        {
            if (pl is not { IsValid: true, PawnIsAlive: true } || pl.TeamNum < 2 || pl.PlayerPawn.Value is not { } pw || pw.AbsOrigin is not { } o || pw.EyeAngles is not { } ea) continue;
            var ms = pw.MovementServices != null ? new CCSPlayer_MovementServices(pw.MovementServices.Handle) : null;
            var duck = ms != null && ms.Ducked;
            // how far down, and why: DuckOverride 1, it wants to 2, on its way 4, the plugin's key 8
            var bits = ms == null ? 0 : (ms.DuckOverride ? 1 : 0) | (ms.DesiresDuck ? 2 : 0) | (ms.Ducking ? 4 : 0) | (duckKeys.Contains(pl.Slot) ? 8 : 0);
            var fl = groundFl.TryGetValue(pl.Slot, out var gf) && gf.Tick == Server.TickCount ? gf.Flags : pw.Flags;   // before this tick's push: a teleport clears the ground's
            botRec.AppendLine(string.Join(",", Server.TickCount, pl.Slot, pl.IsBot ? 0 : (long)pl.SteamID, pl.TeamNum,
                o.X.ToString("F1", ic), o.Y.ToString("F1", ic), o.Z.ToString("F1", ic), ea.Y.ToString("F2", ic), ea.X.ToString("F2", ic),   // a head's sway is hundredths a tick
                fl, duck ? 1 : 0, pw.EntitySpottedState.Spotted ? 1 : 0, pw.IsWalking ? 1 : 0, (ms?.DuckAmount ?? 0f).ToString("F2", ic), bits, (ms?.DuckSpeed ?? 0f).ToString("F1", ic)));
        }
        if (Server.TickCount % 640 == 0) BotRecFlush();
    }
}
