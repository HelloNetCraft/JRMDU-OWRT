# JRDU4311 Plug-and-Play Port-2 WAN Configuration Script (`wan_config_port2.md`)

Copy and paste the single-block shell script below into your JRDU4311 OpenWrt console (**UART `38400 8N1` or SSH `root@192.168.33.1` / `root@192.168.5.1`**) to configure:

- **Physical Port 2 (Yellow, `switch0` `port 1`)** -> **`wan` / `wan6`** (`eth0.8`, DHCP client, NAT masquerading enabled)
- **All Other Ports (Yellow `1, 3–7` + Blue `8`, `switch0` `ports 0 2 3 4 5 6 7`)** -> **`br-lan`** (`eth0.960`, untagged)
- **Router IP & Plug-and-Play DHCP:** **`192.168.5.1/24`** with DHCPv4 server (**`192.168.5.100–249`**, `12h` lease)

> [!WARNING]
> **Port Wiring & PoE Rules:**
> - Plug your ISP ONT or upstream router LAN into **Yellow Port 2** (`1–7` are Reverse-PoE inputs only and are safe for standard routers).
> - Make sure your upstream router on Port 2 does **not** use the **`192.168.5.x`** subnet (it will conflict with `br-lan`).
> - **Port 8 (Blue)** is part of `br-lan` and still outputs **Active 48V–54V IEEE 802.3af/at PoE (PSE)** via hardware MSP430 — **never** plug 24V passive PoE devices into Port 8.

---

## One-Step Copy & Paste Script

Paste the entire block below into the OpenWrt root shell (`root@OpenWrt:~#`) and press **Enter**:

```sh
cat <<'EOF' > /tmp/setup_port2_wan.sh
#!/bin/sh
set -e
trap '' HUP

fail_revert() {
    echo "[ERROR] Configuration aborted: $1"
    uci -q revert network || true
    uci -q revert dhcp || true
    uci -q revert firewall || true
    exit 1
}

[ -r /tmp/sysinfo/model ] || fail_revert "Missing /tmp/sysinfo/model"
grep -qi "jrdu4311" /tmp/sysinfo/model || fail_revert "Wrong hardware model: $(cat /tmp/sysinfo/model)"
swconfig dev switch0 help >/dev/null 2>&1 || fail_revert "Switch switch0 (RTL8370B) not found"

echo "[1/5] Backing up current network/dhcp/firewall to /tmp/net_backup_port2wan ..."
mkdir -p /tmp/net_backup_port2wan
cp /etc/config/network /etc/config/dhcp /etc/config/firewall /tmp/net_backup_port2wan/

echo "[2/5] Staging Port-2 WAN (VLAN 8) + Plug-and-Play LAN (VLAN 960, 192.168.5.1) ..."
if ! uci -q get network.loopback >/dev/null; then
    uci set network.loopback='interface'
    uci set network.loopback.device='lo'
    uci set network.loopback.proto='static'
    uci add_list network.loopback.ipaddr='127.0.0.1/8'
fi

while uci -q delete network.@device[0]; do :; done
while uci -q delete network.@switch_vlan[0]; do :; done
while uci -q delete network.@switch[0]; do :; done
uci -q delete network.lan || true
uci -q delete network.wan || true
uci -q delete network.wan6 || true

uci set network.br_lan='device'
uci set network.br_lan.name='br-lan'
uci set network.br_lan.type='bridge'
uci add_list network.br_lan.ports='eth0.960'

uci set network.lan='interface'
uci set network.lan.device='br-lan'
uci set network.lan.proto='static'
uci set network.lan.ipaddr='192.168.5.1/24'
uci set network.lan.ip6assign='60'

uci set network.wan='interface'
uci set network.wan.device='eth0.8'
uci set network.wan.proto='dhcp'

uci set network.wan6='interface'
uci set network.wan6.device='eth0.8'
uci set network.wan6.proto='dhcpv6'

uci set network.switch0='switch'
uci set network.switch0.name='switch0'
uci set network.switch0.reset='1'
uci set network.switch0.enable_vlan='1'
uci set network.switch0.enable_vlan4k='1'

uci set network.vlan_lan='switch_vlan'
uci set network.vlan_lan.device='switch0'
uci set network.vlan_lan.vlan='960'
uci set network.vlan_lan.ports='0 2 3 4 5 6 7 9t'
uci set network.vlan_lan.fid='0'

uci set network.vlan_wan='switch_vlan'
uci set network.vlan_wan.device='switch0'
uci set network.vlan_wan.vlan='8'
uci set network.vlan_wan.ports='1 9t'
uci set network.vlan_wan.fid='1'

echo "[3/5] Configuring DHCPv4 server on LAN and ignoring WAN ..."
uci -q delete dhcp.lan.ignore || true
uci set dhcp.lan='dhcp'
uci set dhcp.lan.interface='lan'
uci set dhcp.lan.dhcpv4='server'
uci set dhcp.lan.start='100'
uci set dhcp.lan.limit='150'
uci set dhcp.lan.leasetime='12h'
uci set dhcp.lan.force='1'
uci set dhcp.lan.ra='server'
uci set dhcp.lan.dhcpv6='server'
uci set dhcp.lan.ra_slaac='1'

uci set dhcp.wan='dhcp'
uci set dhcp.wan.interface='wan'
uci set dhcp.wan.ignore='1'

echo "[4/5] Verifying firewall LAN/WAN zones and NAT masquerading ..."
find_fw_zone() {
    for s in $(uci -q show firewall | sed -n "s/^firewall\.\([^.=]*\)=zone$/\1/p"); do
        if [ "$(uci -q get "firewall.$s.name")" = "$1" ]; then
            echo "$s"
            return 0
        fi
    done
    return 1
}

LAN_Z="$(find_fw_zone lan || true)"
[ -n "$LAN_Z" ] || LAN_Z="lan_zone"
uci set "firewall.$LAN_Z=zone"
uci set "firewall.$LAN_Z.name=lan"
uci -q delete "firewall.$LAN_Z.network" || true
uci add_list "firewall.$LAN_Z.network=lan"
uci set "firewall.$LAN_Z.input=ACCEPT"
uci set "firewall.$LAN_Z.output=ACCEPT"
uci set "firewall.$LAN_Z.forward=ACCEPT"

WAN_Z="$(find_fw_zone wan || true)"
[ -n "$WAN_Z" ] || WAN_Z="wan_zone"
uci set "firewall.$WAN_Z=zone"
uci set "firewall.$WAN_Z.name=wan"
uci -q delete "firewall.$WAN_Z.network" || true
uci add_list "firewall.$WAN_Z.network=wan"
uci add_list "firewall.$WAN_Z.network=wan6"
uci set "firewall.$WAN_Z.input=REJECT"
uci set "firewall.$WAN_Z.output=ACCEPT"
uci set "firewall.$WAN_Z.forward=DROP"
uci set "firewall.$WAN_Z.masq=1"
uci set "firewall.$WAN_Z.mtu_fix=1"

FWD_OK=""
for f in $(uci -q show firewall | sed -n "s/^firewall\.\([^.=]*\)=forwarding$/\1/p"); do
    if [ "$(uci -q get "firewall.$f.src")" = "lan" ] && [ "$(uci -q get "firewall.$f.dest")" = "wan" ]; then
        FWD_OK="1"
        break
    fi
done
if [ -z "$FWD_OK" ]; then
    uci set firewall.lan_wan='forwarding'
    uci set firewall.lan_wan.src='lan'
    uci set firewall.lan_wan.dest='wan'
fi

echo "[5/5] Committing to flash (/overlay) and applying live settings ..."
uci commit network || fail_revert "uci commit network failed"
uci commit dhcp || fail_revert "uci commit dhcp failed"
uci commit firewall || fail_revert "uci commit firewall failed"
sync

echo "Applying network, dnsmasq, and firewall (if over SSH from 192.168.33.1, reconnect to 192.168.5.1 via DHCP)..."
/etc/init.d/network reload
sleep 2
/etc/init.d/dnsmasq restart
/etc/init.d/firewall restart

echo "=== DONE: Port 2 WAN + Plug-and-Play 192.168.5.1 LAN Active ==="
swconfig dev switch0 show | grep -E "VLAN|ports:|fid:" || true
brctl show || true
EOF
sh -n /tmp/setup_port2_wan.sh && sh /tmp/setup_port2_wan.sh && rm -f /tmp/setup_port2_wan.sh
```

---

## After Running the Script

1. **Set your PC Ethernet adapter to automatic DHCP** (if you previously used a static IP like `192.168.33.2`).
2. **Plug your upstream router / ISP modem into Physical Port 2 (Yellow).**
3. **Access OpenWrt:**
   - **LuCI Web UI:** `http://192.168.5.1/`
   - **SSH:** `ssh root@192.168.5.1`
4. **Verify status (optional):**
   ```sh
   swconfig dev switch0 show | grep -E "VLAN|ports:|fid:|link:"
   brctl show
   ifstatus wan
   ifstatus lan
   ```
   - `VLAN 8` (`wan`) must show `ports: 1 9t` (`fid: 1`).
   - `VLAN 960` (`br-lan`) must show `ports: 0 2 3 4 5 6 7 9t` (`fid: 0`).
   - `br-lan` must bridge `eth0.960` at `192.168.5.1/24`.
