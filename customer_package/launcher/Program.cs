using System;
using System.Diagnostics;
using System.IO;

internal static class Program
{
    private const string DashboardUrl = "https://aegis.localhost";

    private static int Main(string[] args)
    {
        bool stop = args.Length == 1 && string.Equals(args[0], "--stop", StringComparison.OrdinalIgnoreCase);
        bool help = args.Length == 1 && string.Equals(args[0], "--help", StringComparison.OrdinalIgnoreCase);
        if (help)
        {
            PrintUsage();
            return 0;
        }
        if (args.Length > 1 || (args.Length == 1 && !stop))
        {
            PrintUsage();
            return 2;
        }

        string root = AppDomain.CurrentDomain.BaseDirectory;
        string scriptName = stop
            ? "stop.ps1"
            : File.Exists(Path.Combine(root, ".env.customer")) ? "start.ps1" : "install.ps1";
        string scriptPath = Path.Combine(root, scriptName);
        if (!File.Exists(scriptPath))
        {
            Console.Error.WriteLine("Could not find " + scriptName + " beside Aegis.exe.");
            PauseBeforeExit();
            return 1;
        }

        string powershell = Path.Combine(
            Environment.SystemDirectory,
            @"WindowsPowerShell\v1.0\powershell.exe");
        if (!File.Exists(powershell))
        {
            Console.Error.WriteLine("Windows PowerShell 5.1 is required.");
            PauseBeforeExit();
            return 1;
        }

        Console.WriteLine(stop ? "Stopping Aegis..." : "Starting Aegis...");
        var startInfo = new ProcessStartInfo
        {
            FileName = powershell,
            Arguments = "-NoLogo -NoProfile -ExecutionPolicy Bypass -File \"" + scriptPath + "\"",
            WorkingDirectory = root,
            UseShellExecute = false,
            CreateNoWindow = false
        };

        using (Process process = Process.Start(startInfo))
        {
            if (process == null)
            {
                Console.Error.WriteLine("Could not start Windows PowerShell.");
                PauseBeforeExit();
                return 1;
            }

            process.WaitForExit();
            if (process.ExitCode != 0)
            {
                Console.Error.WriteLine("Aegis command failed with exit code " + process.ExitCode + ".");
                PauseBeforeExit();
                return process.ExitCode;
            }
        }

        if (!stop)
        {
            Console.WriteLine("Aegis is running at " + DashboardUrl);
            Console.WriteLine("If the browser warns about the local certificate, review and trust customer-data\\tls\\ca.crt, then reload.");
            Process.Start(new ProcessStartInfo(DashboardUrl) { UseShellExecute = true });
        }

        PauseBeforeExit();
        return 0;
    }

    private static void PrintUsage()
    {
        Console.WriteLine("Aegis Windows launcher");
        Console.WriteLine("  Aegis.exe          Install on first run, otherwise start Aegis.");
        Console.WriteLine("  Aegis.exe --stop   Stop Aegis without deleting its database.");
        Console.WriteLine("  Aegis.exe --help   Show this help.");
    }

    private static void PauseBeforeExit()
    {
        if (!Console.IsInputRedirected)
        {
            Console.WriteLine("Press any key to close this window.");
            Console.ReadKey(true);
        }
    }
}
