using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

namespace LithoLogStudio
{
    static class Program
    {
        [STAThread]
        static void Main()
        {
            try
            {
                string baseDir = AppDomain.CurrentDomain.BaseDirectory;
                string venvPython = Path.Combine(baseDir, ".venv", "Scripts", "python.exe");
                string venvPythonW = Path.Combine(baseDir, ".venv", "Scripts", "pythonw.exe");
                string pythonExe = File.Exists(venvPythonW) ? venvPythonW : (File.Exists(venvPython) ? venvPython : "pythonw.exe");
                ProcessStartInfo psi = new ProcessStartInfo();
                psi.FileName = pythonExe;
                psi.Arguments = "-m litholog.studio";
                psi.WorkingDirectory = baseDir;
                psi.UseShellExecute = false;
                psi.CreateNoWindow = true;

                Process p = Process.Start(psi);
                if (p != null)
                {
                    p.WaitForExit();
                }
            }
            catch (Exception ex)
            {
                MessageBox.Show("Failed to launch LithoLog Studio: " + ex.Message, "LithoLog Studio Error", MessageBoxButtons.OK, MessageBoxIcon.Error);
            }
        }
    }
}
