// "Install recap.exe": the Windows installer's front door. It runs install.ps1 (next to it) in a
// console window and waits for Enter at the end, like the old "Install recap.bat". Being a
// program, not a batch file, it carries the publisher's name (Properties > Details, and the
// "Open File - Security Warning" once it is signed) and recap's icon. Built by
// packaging/build_bundle.py with the C# compiler of the .NET Framework in every Windows 10/11;
// @...@ are filled in there.
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;

[assembly: AssemblyTitle("recap @VERSION@ installer")]
[assembly: AssemblyDescription("Installs recap @VERSION@ for this user (no administrator rights needed)")]
[assembly: AssemblyCompany("@PUBLISHER@")]
[assembly: AssemblyProduct("recap")]
[assembly: AssemblyCopyright("@PUBLISHER@, MIT License")]
[assembly: AssemblyVersion("@NUMVERSION@")]
[assembly: AssemblyFileVersion("@NUMVERSION@")]
[assembly: AssemblyInformationalVersion("@VERSION@")]

static class Installer
{
    static int Main(string[] args)
    {
        string here = AppDomain.CurrentDomain.BaseDirectory;
        string script = Path.Combine(here, "install.ps1");
        if (!File.Exists(script) || !File.Exists(Path.Combine(here, "recap-env.tar")))
        {
            Console.Error.WriteLine("The installer's files are not next to this program.");
            Console.Error.WriteLine("Unzip the whole recap folder first (right-click the .zip > Extract All...),");
            Console.Error.WriteLine("then double-click \"Install recap.exe\" in the unzipped folder.");
            return Done(1);
        }
        string extra = args.Length > 0 ? " \"" + args[0].Replace("\"", "") + "\"" : "";
        var info = new ProcessStartInfo("powershell.exe",
            "-NoProfile -ExecutionPolicy Bypass -File \"" + script + "\"" + extra);
        info.UseShellExecute = false;
        info.WorkingDirectory = here;
        try
        {
            using (Process p = Process.Start(info))
            {
                p.WaitForExit();
                return Done(p.ExitCode);
            }
        }
        catch (Exception e)
        {
            Console.Error.WriteLine("Could not start PowerShell: " + e.Message);
            return Done(1);
        }
    }

    static int Done(int code)
    {
        Console.WriteLine();
        Console.WriteLine(code == 0 ? "recap is installed." : "The installation did not finish (code " + code + ").");
        Console.WriteLine("Press Enter to close this window.");
        Console.ReadLine();
        return code;
    }
}
