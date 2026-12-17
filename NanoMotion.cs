using System;
using System.Globalization;
using System.Linq;
using System.IO;
using Newtonsoft.Json.Linq;

static class NanoMotion
{
    const string NanoId = @"HID\VID_0A95&PID_0003";
    const string Profile = "HeadMouse Nano";
    const string Dpi = "Output DPI";
    const string SpeedParameters = "Input speed calculation parameters";
    const string HalfLife = "Time in ms after which an output is weighted at half its original value.";
    const string Acceleration = "Whole or horizontal accel parameters";

    static int Startup(string action)
    {
        string folder = Environment.GetFolderPath(Environment.SpecialFolder.Startup);
        if (String.IsNullOrEmpty(folder)) throw new IOException("Startup folder is unavailable.");
        string path = Path.Combine(folder, "HugaM\u00fas.lnk");
        string app = Path.GetFullPath(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "..", "HugaMouse.exe"));
        dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell", true));
        dynamic link = shell.CreateShortcut(path);
        bool exists = File.Exists(path);
        if (exists && (!String.Equals((string)link.TargetPath, app, StringComparison.OrdinalIgnoreCase)
            || (string)link.Arguments != "--login"))
        {
            Console.WriteLine("other");
            return 0;
        }
        if (action == "on" && !exists)
        {
            if (!File.Exists(app)) throw new FileNotFoundException("HugaMouse.exe");
            link.TargetPath = app;
            link.Arguments = "--login";
            link.WorkingDirectory = Path.GetDirectoryName(app);
            link.Description = "Huga Mouse - HeadMouse Nano / SmartCU";
            link.Save();
        }
        if (action == "off" && exists) File.Delete(path);
        Console.WriteLine(File.Exists(path) ? "on" : "off");
        return 0;
    }

    [STAThread]
    static int Main(string[] args)
    {
        try
        {
            if (args.Length==2 && args[0]=="startup") return Startup(args[1]);
            VersionHelper.ValidOrThrow();
            if (!MultiHandleDevice.GetList().Any(device =>
                String.Equals(device.id, NanoId, StringComparison.OrdinalIgnoreCase)))
                return 2;

            var before = DriverConfig.GetActive().ToJObject();
            var settings = (JObject)before.DeepClone();
            var devices = (JArray)settings["devices"];
            var profiles = (JArray)settings["profiles"];
            var deviceEntry = devices.OfType<JObject>().SingleOrDefault(entry =>
                String.Equals((string)entry["id"], NanoId, StringComparison.OrdinalIgnoreCase));
            var profileName = deviceEntry == null ? null : (string)deviceEntry["profile"];

            if (args.Length == 1 && args[0] == "read")
            {
                var activeProfile = profiles.OfType<JObject>().FirstOrDefault(entry =>
                    (string)entry["name"] == profileName) ?? (JObject)profiles[0];
                var deviceConfig = deviceEntry == null ? settings["defaultDeviceConfig"] : deviceEntry["config"];
                var gain = (bool)deviceConfig["disable"] ? 100 : (int)activeProfile[Dpi] / 10;
                var smoothing = (bool)deviceConfig["disable"] ? 0 : (int)activeProfile[SpeedParameters][HalfLife];
                var data = (JArray)activeProfile[Acceleration]["data"];
                var jitter = (string)activeProfile[Acceleration]["mode"] == "lut" && data.Count >= 4
                    ? (int)Math.Round((1.0 - (double)data[1]) * 100) : 0;
                Console.WriteLine("{0} {1} {2}", gain, smoothing, jitter);
                return 0;
            }

            if (deviceEntry != null && profileName != Profile)
                throw new InvalidOperationException("The Nano already has a different device profile.");
            if (devices.Any(entry => entry != deviceEntry && (string)entry["profile"] == Profile))
                throw new InvalidOperationException("Another mouse is using the Nano profile.");
            var nanoProfile = profiles.OfType<JObject>().SingleOrDefault(entry => (string)entry["name"] == Profile);
            if (nanoProfile == profiles[0])
                throw new InvalidOperationException("The Nano profile is currently the shared default.");

            if (args.Length == 1 && args[0] == "off")
            {
                if (deviceEntry != null) deviceEntry.Remove();
                if (nanoProfile != null) nanoProfile.Remove();
            }
            else
            {
                int gain, smoothing, jitter;
                if (args.Length != 4 || args[0] != "apply" ||
                    !Int32.TryParse(args[1], NumberStyles.None, CultureInfo.InvariantCulture, out gain) ||
                    !Int32.TryParse(args[2], NumberStyles.None, CultureInfo.InvariantCulture, out smoothing) ||
                    !Int32.TryParse(args[3], NumberStyles.None, CultureInfo.InvariantCulture, out jitter) ||
                    gain < 50 || gain > 300 || smoothing < 0 || smoothing > 100 || jitter < 0 || jitter > 80)
                    return 3;

                if (nanoProfile == null)
                {
                    nanoProfile = DriverConfig.GetDefault().ToJObject()["profiles"][0].Value<JObject>();
                    nanoProfile = (JObject)nanoProfile.DeepClone();
                    nanoProfile["name"] = Profile;
                    profiles.Add(nanoProfile);
                }
                nanoProfile[Dpi] = gain * 10;
                nanoProfile[SpeedParameters][HalfLife] = smoothing;
                // Preserve full gain during intentional movement and reduce gain in the smallest steps.
                var curve = (JObject)nanoProfile[Acceleration];
                curve["mode"] = jitter == 0 ? "noaccel" : "lut";
                curve["Gain / Velocity"] = false;
                curve["data"] = jitter == 0 ? new JArray() : new JArray(0.10, 1.0 - jitter / 100.0, 0.30, 1.0, 1.0, 1.0);
                if (deviceEntry == null)
                {
                    var config = DriverConfig.GetDefault().ToJObject()["defaultDeviceConfig"].DeepClone();
                    devices.Add(new JObject {
                        {"name", Profile}, {"id", NanoId}, {"profile", Profile}, {"config", config}
                    });
                    deviceEntry = (JObject)devices.Last;
                }
                else
                {
                    deviceEntry["config"]["disable"] = false;
                }
                var nanoConfig = (JObject)deviceEntry["config"];
                nanoConfig.Remove("setExtraInfo");
            }

            if (!JToken.DeepEquals(before, settings))
            {
                var update = DriverConfig.Convert(settings.ToString());
                if (update.Item1 == null)
                    throw new InvalidOperationException(update.Item2);
                var expected = update.Item1.ToJObject();
                update.Item1.Activate();
                if (!JToken.DeepEquals(expected, DriverConfig.GetActive().ToJObject()))
                    throw new InvalidOperationException("Driver readback did not match the Nano settings.");
            }
            return 0;
        }
        catch (Exception error)
        {
            Console.Error.WriteLine(error.Message);
            return 1;
        }
    }
}
