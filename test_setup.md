# Target Lab Topology

```
Ubuntu Host (KVM)
│
├── virbr0 (192.168.122.0/24)  ← WAN (NAT to Internet)
│        │
│        └── ether1 (CHR – WAN)
│
├── lab-br (10.10.10.0/24)     ← LAN (isolated bridge)
│        │
│        ├── ether2 (CHR – LAN)
│        └── eth0 (Ubuntu Client VM)
```

You will enforce **data limits on the LAN user** (Ubuntu VM).

---

# 1. HOST CONFIGURATION (Linux / KVM)

## 1.1 Create an isolated LAN bridge

On the host:

```bash
sudo nmcli connection add type bridge ifname lab-br con-name lab-br
sudo nmcli connection up lab-br
```

Verify:

```bash
ip addr show lab-br
```

(No IP required on host.)

---

## 1.2 CHR VM NICs (2 NICs REQUIRED)

Configure the MikroTik CHR VM with:

| NIC   | Source          | Network            | Purpose |
| ----- | --------------- | ------------------ | ------- |
| NIC 1 | Virtual Network | `default` (virbr0) | WAN     |
| NIC 2 | Bridge          | `lab-br`           | LAN     |
| Model | virtio          |                    |         |

---

## 1.3 Ubuntu Client VM NIC

Ubuntu VM:

* NIC Source: **Bridge**
* Bridge: `lab-br`
* Model: virtio

---

# 2. MIKROTIK CHR CONFIGURATION

## 2.1 Identify interfaces

```mikrotik
/interface print
```

Assume:

* `ether1` = WAN
* `ether2` = LAN

---

## 2.2 WAN setup (DHCP client)

```mikrotik
/ip dhcp-client add interface=ether1 disabled=no
```

Verify:

```mikrotik
/ip address print
/ping 185.55.224.24
```

---

## 2.3 LAN setup (static IP + DHCP server)

```mikrotik
/ip address add address=10.10.10.1/24 interface=ether2
```

### DHCP Server

```mikrotik
/ip pool add name=lan-pool ranges=10.10.10.100-10.10.10.200
/ip dhcp-server add name=lan-dhcp interface=ether2 address-pool=lan-pool disabled=no
/ip dhcp-server network add address=10.10.10.0/24 gateway=10.10.10.1 dns-server=8.8.8.8
```

---

## 2.4 NAT (LAN → Internet)

```mikrotik
/ip firewall nat add chain=srcnat out-interface=ether1 action=masquerade
```

---

## 2.5 Minimal firewall (safe for lab)

```mikrotik
/ip firewall filter
add chain=input connection-state=established,related action=accept
add chain=input in-interface=ether2 action=accept
add chain=input protocol=icmp action=accept
add chain=input action=drop
```

---

### 3 Enable Hotspot on LAN

```mikrotik
/ip hotspot setup
```

Choose:
```mikrotik
hotspot interface: ether2
local address of network: 10.10.10.1/24
masquerade network: yes
address pool of network: 10.10.10.50-10.10.10.80
select certificate: none
ip address of smtp server: 0.0.0.0
dns servers: 8.8.8.8
dns name: hotspot.local
```
---

# 4. UBUNTU CLIENT VM CONFIGURATION

Ubuntu will auto-configure via DHCP.

Verify:

```bash
ip a
ip route
ping 10.10.10.1
ping 8.8.8.8
```

---

## Generate traffic to test quota

```bash
sudo apt install iperf3 wget
wget http://speedtest.tele2.net/100MB.zip
```

Or:

```bash
iperf3 -c iperf.he.net -t 60
```

When quota hits:

* Internet stops
* Queue counter reaches limit

---

# 5. VERIFY FROM MIKROTIK

```mikrotik
/queue simple print stats
/ip hotspot active print
```

---

# 6. COMMON FAILURE POINTS (IMPORTANT)

| Symptom                    | Cause                |
| -------------------------- | -------------------- |
| Ubuntu has no IP           | Wrong bridge         |
| Ping works but no internet | NAT missing          |
| API/SSH blocked            | Firewall input chain |
| Queue not counting         | Wrong target IP      |
| Hotspot page not showing   | DNS redirect blocked |
