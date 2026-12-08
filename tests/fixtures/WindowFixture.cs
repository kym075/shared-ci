using System;
using System.Diagnostics;
using System.Threading;
using System.Windows.Forms;

static class WindowFixture
{
    [STAThread]
    static int Main(string[] args)
    {
        string mode = args.Length == 0 ? "window" : args[0];
        if (mode == "exit") return 7;
        if (mode == "hidden") { Thread.Sleep(30000); return 0; }
        if (mode == "child")
        {
            using (var child = Process.Start(Application.ExecutablePath, "window"))
            {
                child.WaitForExit();
                return child.ExitCode;
            }
        }
        Application.Run(new Form { Text = "shared-ci fixture", Width = 300, Height = 180 });
        return 0;
    }
}
