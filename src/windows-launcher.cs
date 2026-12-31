// "HX Edit Unbound.exe" of an installed editor (docs/INSTALLER.md): starts the version current.txt names, or the one
// before it when that one is not whole. --go-back: make the version before the current one, after asking.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Text.RegularExpressions;
using System.Windows.Forms;

static class WindowsLauncher
{
    const string Title = "HX Edit Unbound";
    static readonly string Root = AppDomain.CurrentDomain.BaseDirectory;

    static string Python(string version) { return Path.Combine(Root, "versions", version, "runtime", "pythonw.exe"); }
    static string Entry(string version) { return Path.Combine(Root, "versions", version, "editor", "src", "start-hx-edit-nam.pyw"); }

    // The version current.txt or previous.txt names, or null when that one is not there whole.
    static string Named(string which)
    {
        try
        {
            var name = File.ReadAllText(Path.Combine(Root, which + ".txt")).Trim();
            return Regex.IsMatch(name, @"^\d{1,4}\.\d{1,4}\.\d{1,4}(-test\.\d{1,4})?$")
                && File.Exists(Python(name)) && File.Exists(Entry(name)) ? name : null;
        }
        catch (IOException) { return null; }
        catch (UnauthorizedAccessException) { return null; }
    }

    static void Write(string which, string version)
    {
        var file = Path.Combine(Root, which + ".txt");
        File.WriteAllText(file + ".new", version);
        if (File.Exists(file)) File.Replace(file + ".new", file, null); else File.Move(file + ".new", file);
    }

    static void Start(string version, IEnumerable<string> args)
    {
        var line = "\"" + Entry(version) + "\"";
        var given = new List<string>(args);
        // (everything on for a Floor with HX Unbound firmware, as start.ps1 does; other devices name their own)
        if (!given.Contains("--lt-nam") && !given.Contains("--hx-nam")) line += " --unbound";
        foreach (var arg in given)
        {
            if (!Regex.IsMatch(arg, @"^[\w\-]+$")) throw new ArgumentException("Unknown option: " + arg);
            line += " " + arg;
        }
        var start = new ProcessStartInfo(Python(version), line)
        {
            UseShellExecute = false,
            WorkingDirectory = Path.Combine(Root, "versions", version, "editor")
        };
        // A Python of the player's own must not reach into this one
        foreach (var name in new[] { "PYTHONHOME", "PYTHONPATH", "PYTHONSTARTUP" }) start.EnvironmentVariables.Remove(name);
        start.EnvironmentVariables["PYTHONNOUSERSITE"] = "1";
        using (Process.Start(start)) { }
    }

    [STAThread]
    static int Main(string[] args)
    {
        try
        {
            string current = Named("current"), previous = Named("previous");
            if (args.Length == 1 && args[0] == "--go-back")
            {
                if (previous == null || previous == current)
                {
                    MessageBox.Show("There is no earlier version on this PC to go back to.", Title, MessageBoxButtons.OK, MessageBoxIcon.Information);
                    return 0;
                }
                if (MessageBox.Show("Go back to version " + previous + "?\n\nYour captures and settings stay as they are. "
                        + "The version you have now stays on this PC too, so you can switch again the same way.",
                        Title, MessageBoxButtons.OKCancel, MessageBoxIcon.Question) != DialogResult.OK) return 0;
                Write("current", previous);
                if (current != null) Write("previous", current);
                return 0;
            }
            var version = current ?? previous;
            if (version == null)
                throw new FileNotFoundException("HX Edit Unbound is not complete on this PC. Run its setup file again.");
            Start(version, args);
            return 0;
        }
        catch (Exception error)
        {
            MessageBox.Show(error.Message, Title, MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
