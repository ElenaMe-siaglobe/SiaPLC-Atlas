/* MIT License · Copyright (c) 2026 Elena Me · SiaPLC-AiStudio (SiaGlobe, SiaPLC) · Source: https://siaplc.ru · MANIFEST-CODE-MIT */
using System;
using System.Collections.Generic;
using System.Linq;
using System.Net;
using System.Net.NetworkInformation;
using System.Net.Sockets;
using System.Runtime.InteropServices;

namespace SiaPLCAtlas.Services;

/// <summary>Выбранный LAN-адрес и причина выбора — для подвала окна и диагностики.</summary>
public sealed record LanAddressInfo(string Address, string InterfaceName, bool IsPrivate, bool HasGateway, string Detail)
{
    public bool IsAvailable => Address != "127.0.0.1";
    public string Url(int port) => "http://" + Address + ":" + port + "/";
}

/// <summary>
/// Детерминированный выбор LAN IPv4 этого ПК. Сначала — физический адаптер
/// с default route и частным RFC1918-адресом; loopback, 169.254/APIPA и типовые
/// виртуальные/VPN-адаптеры исключаются. Если частного адреса нет — честный
/// fallback на loopback, чтобы пользователь видел URL только этого ПК.
/// </summary>
public static class NetAddress
{
    [DllImport("iphlpapi.dll")]
    private static extern uint GetBestInterface(uint destAddr, out uint bestInterface);

    private static readonly string[] VirtualHints =
    {
        "virtual", "hyper-v", "vethernet", "vmware", "virtualbox", "vbox", "vpn", "wintun",
        "wireguard", "tailscale", "zerotier", "loopback", "bluetooth", "npcap", "docker",
        "wsl", "hamachi", "openvpn", "clash", "sing-box", "radmin", "parallels", "qemu",
        "teredo", "isatap", "tap-", "tap ", "tun", "ppp", "modem"
    };

    public static string LanIp() => Resolve().Address;

    public static LanAddressInfo Resolve()
    {
        try
        {
            uint? bestIndex = null;
            try
            {
                // GetBestInterface только спрашивает таблицу маршрутов, сетевого трафика нет.
                if (GetBestInterface(0x08080808u, out uint index) == 0) bestIndex = index;
            }
            catch
            {
                // без iphlpapi используем оценки шлюза/типа адаптера
            }

            var candidates = new List<(int Score, int Index, string Address, LanAddressInfo Info)>();
            foreach (var nic in NetworkInterface.GetAllNetworkInterfaces())
            {
                if (nic.OperationalStatus != OperationalStatus.Up) continue;
                if (nic.NetworkInterfaceType is NetworkInterfaceType.Loopback or NetworkInterfaceType.Tunnel or NetworkInterfaceType.Ppp)
                    continue;

                var props = nic.GetIPProperties();
                int index = -1;
                try { index = props.GetIPv4Properties()?.Index ?? -1; } catch { }
                bool isVirtual = IsVirtual(nic.Name + " " + nic.Description);
                bool hasGateway = props.GatewayAddresses.Any(g =>
                    g.Address.AddressFamily == AddressFamily.InterNetwork && !IPAddress.Any.Equals(g.Address));

                int baseScore = 0;
                if (bestIndex.HasValue && index == bestIndex.Value) baseScore += 1000;
                if (hasGateway) baseScore += 200;
                if (nic.NetworkInterfaceType is NetworkInterfaceType.Ethernet or NetworkInterfaceType.GigabitEthernet or NetworkInterfaceType.Wireless80211)
                    baseScore += 30;
                if (isVirtual) baseScore -= 1500;

                foreach (var unicast in props.UnicastAddresses)
                {
                    var address = unicast.Address;
                    if (address.AddressFamily != AddressFamily.InterNetwork) continue;
                    if (IPAddress.IsLoopback(address) || IsApipa(address)) continue;

                    byte[] bytes = address.GetAddressBytes();
                    bool isPrivate = IsRfc1918(bytes);
                    int addressScore = isPrivate ? 120 : -80;
                    if (bytes[0] == 192 && bytes[1] == 168) addressScore += 20;
                    if (bytes[0] == 10) addressScore += 10;
                    if (isVirtual) addressScore -= 500;
                    var info = new LanAddressInfo(address.ToString(), nic.Name, isPrivate, hasGateway,
                        isVirtual ? "virtual adapter excluded" : "physical adapter");
                    candidates.Add((baseScore + addressScore, index, address.ToString(), info));
                }
            }

            var chosen = candidates
                .OrderByDescending(c => c.Score)
                .ThenBy(c => c.Index)
                .ThenBy(c => c.Address, StringComparer.Ordinal)
                .FirstOrDefault();
            if (chosen.Info is not null) return chosen.Info;
        }
        catch (Exception error)
        {
            FileLogger.Write("сеть: LAN-адрес не определён — " + error.Message);
        }

        return new LanAddressInfo("127.0.0.1", "", false, false, "private LAN IPv4 not found");
    }

    private static bool IsVirtual(string name)
    {
        var text = name.ToLowerInvariant();
        return VirtualHints.Any(hint => text.Contains(hint, StringComparison.Ordinal));
    }

    private static bool IsApipa(IPAddress address)
    {
        byte[] b = address.GetAddressBytes();
        return b.Length == 4 && b[0] == 169 && b[1] == 254;
    }

    private static bool IsRfc1918(byte[] b)
    {
        if (b.Length != 4) return false;
        return b[0] == 10
            || (b[0] == 172 && b[1] >= 16 && b[1] <= 31)
            || (b[0] == 192 && b[1] == 168);
    }
}
