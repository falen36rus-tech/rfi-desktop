using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Diagnostics;
using System.Collections.Generic;
using System.Web.Script.Serialization;
using System.Windows.Forms;

[assembly: AssemblyTitle("Рабочая область RFI")]
[assembly: AssemblyDescription("Постоянный запуск последнего опубликованного релиза RFI")]
[assembly: AssemblyVersion("1.0.0.0")]

public static class RfiLauncher
{
    public static string SelectLatest(string root)
    {
        if (!Directory.Exists(root))
            throw new IOException("Общая папка RFI недоступна. Проверьте подключение к сети организации.");
        var releases = new List<Tuple<Version, string>>();
        foreach (string folder in Directory.GetDirectories(root, "release_*"))
        {
            string app = Path.Combine(folder, "RFI_Desktop");
            string exe = Path.Combine(app, "RFI_Desktop.exe");
            string metadata = Path.Combine(app, "BUILD_INFO.json");
            if (!File.Exists(exe) || !File.Exists(metadata) ||
                !File.Exists(Path.Combine(app, "_internal", "python312.dll")) ||
                !File.Exists(Path.Combine(app, "_internal", "PySide6", "plugins", "platforms", "qwindows.dll")))
                continue;
            try
            {
                var data = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(File.ReadAllText(metadata));
                object value;
                Version version;
                if (data.TryGetValue("version", out value) && Version.TryParse(Convert.ToString(value), out version))
                    releases.Add(Tuple.Create(version, exe));
            }
            catch (ArgumentException) { }
            catch (InvalidOperationException) { }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }
        var latest = releases.OrderByDescending(x => x.Item1).ThenBy(x => x.Item2, StringComparer.OrdinalIgnoreCase).FirstOrDefault();
        if (latest == null)
            throw new IOException("В общей папке нет готового релиза RFI. Обратитесь к ответственному за обновление программы.");
        return latest.Item2;
    }

    [STAThread]
    public static void Main()
    {
        try
        {
            string root = Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location);
            string settings = Path.Combine(root, "server.txt");
            if (File.Exists(settings))
                root = File.ReadAllText(settings).Trim();
            string exe = SelectLatest(root);
            Process.Start(new ProcessStartInfo(exe) { WorkingDirectory = root, UseShellExecute = true });
        }
        catch (Exception error)
        {
            MessageBox.Show("Не удалось открыть RFI.\n\n" + error.Message,
                "Запуск RFI", MessageBoxButtons.OK, MessageBoxIcon.Information);
        }
    }
}
