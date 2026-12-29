import platform
import sys
import socket
import shutil
import subprocess
import json
import ipaddress
import time

from pathlib import Path
from importlib.metadata import version, PackageNotFoundError

from flask import Blueprint, render_template, jsonify, request

from services.storage_check import inspect_storage

from services.session02_extra import register_extra_routes


workstation_bp = Blueprint("workstation", __name__)


# ==========================================
# DEVICE INFORMATION
# ==========================================

def get_device_model():

    path = Path("/proc/device-tree/model")

    if path.exists():

        try:

            return path.read_text().strip("\x00\r\n")

        except OSError:

            pass

    return platform.machine()


def get_package_status(package):

    try:

        return {
            "name": package,
            "version": version(package),
            "status": "Installed"
        }

    except PackageNotFoundError:

        return {
            "name": package,
            "version": "-",
            "status": "Not Installed"
        }


@workstation_bp.route("/session/2")
def session02():

    return render_template("session02.html")


# ==========================================
# SYSTEM AND SOFTWARE INFORMATION
# ==========================================

@workstation_bp.route("/api/session/2/system")
def system_information():

    disk = shutil.disk_usage(Path.home())

    operating_system = platform.platform()

    if platform.system() == "Linux":

        try:

            operating_system = platform.freedesktop_os_release().get(
                "PRETTY_NAME",
                operating_system
            )

        except OSError:

            pass

    system = {

        "device": get_device_model(),

        "hostname": socket.gethostname(),

        "os": operating_system,

        "architecture": platform.machine(),

        "processor": (
            platform.processor()
            or platform.machine()
        ),

        "python": platform.python_version(),

        "python_path": sys.executable,

        "storage_total": round(
            disk.total / (1024 ** 3),
            2
        ),

        "storage_free": round(
            disk.free / (1024 ** 3),
            2
        )

    }

    packages = [

        "flask",

        "opencv-python",

        "numpy",

        "pandas",

        "scikit-learn",

        "ultralytics",

        "pyserial"

    ]

    software = [

        {
            "name": "Python",
            "version": platform.python_version(),
            "status": "Installed"
        }

    ]

    software.extend(
        get_package_status(package)
        for package in packages
    )

    return jsonify({

        "success": True,

        "system": system,

        "software": software

    })


# ==========================================
# STORAGE VERIFICATION
# ==========================================

@workstation_bp.route("/api/session/2/storage")
def storage_information():

    try:

        data = inspect_storage()

        return jsonify({

            "success": True,

            "devices": data["devices"],

            "volumes": data["volumes"]

        })

    except Exception as error:

        return jsonify({

            "success": False,

            "message": str(error)

        }), 500


# ==========================================
# WINDOWS NETWORK
# ==========================================

def get_windows_network():

    script = r"""
    $ErrorActionPreference = 'Stop'
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8

    @(
        Get-NetIPAddress -AddressFamily IPv4 |
        Select-Object InterfaceAlias, IPAddress, PrefixLength
    ) | ConvertTo-Json -Compress
    """

    result = subprocess.run(

        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            script
        ],

        capture_output=True,

        encoding="utf-8",

        errors="replace",

        timeout=15,

        check=True

    )

    output = result.stdout.strip()

    if not output:

        return []

    data = json.loads(output)

    if isinstance(data, dict):

        data = [data]

    interfaces = []

    for item in data:

        address = item.get("IPAddress")

        if not address:

            continue

        ip = ipaddress.ip_address(address)

        if ip.is_loopback:

            continue

        interfaces.append({

            "interface": item.get(
                "InterfaceAlias",
                "Unknown"
            ),

            "ip_address": address,

            "prefix": item.get("PrefixLength", "-"),

            "status": (

                "Link-local address"

                if ip.is_link_local

                else "IPv4 assigned"

            )

        })

    return interfaces


# ==========================================
# LINUX NETWORK
# ==========================================

def get_linux_network():

    result = subprocess.run(

        ["ip", "-j", "-4", "addr", "show"],

        capture_output=True,

        text=True,

        timeout=10,

        check=True

    )

    data = json.loads(result.stdout)

    interfaces = []

    for interface in data:

        name = interface.get("ifname", "Unknown")

        if name == "lo":

            continue

        for address in interface.get("addr_info", []):

            ip = address.get("local")

            if not ip:

                continue

            interfaces.append({

                "interface": name,

                "ip_address": ip,

                "prefix": address.get(
                    "prefixlen",
                    "-"
                ),

                "status": interface.get(
                    "operstate",
                    "UNKNOWN"
                )

            })

    return interfaces


@workstation_bp.route("/api/session/2/network")
def network_information():

    try:

        operating_system = platform.system()

        if operating_system == "Windows":

            interfaces = get_windows_network()

        elif operating_system == "Linux":

            interfaces = get_linux_network()

        else:

            return jsonify({

                "success": False,

                "message": "Unsupported operating system"

            }), 400

        usable = [

            item for item in interfaces

            if not ipaddress.ip_address(
                item["ip_address"]
            ).is_link_local

            and not ipaddress.ip_address(
                item["ip_address"]
            ).is_loopback

            and not ipaddress.ip_address(
                item["ip_address"]
            ).is_unspecified

            and item["status"] != "DOWN"

        ]

        return jsonify({

            "success": True,

            "hostname": socket.gethostname(),

            "operating_system": operating_system,

            "interface_count": len({

                item["interface"]
                for item in interfaces

            }),

            "address_count": len(interfaces),

            "network_status": (

                "Network address available"

                if usable

                else "No usable IPv4 address detected"

            ),

            "interfaces": interfaces

        })

    except Exception as error:

        return jsonify({

            "success": False,

            "message": str(error)

        }), 500


# ==========================================
# SSH CONNECTIVITY
# ==========================================

def valid_lab_address(address):

    try:

        ip = ipaddress.IPv4Address(address)

    except ipaddress.AddressValueError:

        return False

    networks = [

        "10.0.0.0/8",

        "172.16.0.0/12",

        "192.168.0.0/16",

        "169.254.0.0/16",

        "127.0.0.0/8"

    ]

    return any(

        ip in ipaddress.IPv4Network(network)

        for network in networks

    )


@workstation_bp.route(
    "/api/session/2/ssh-test",
    methods=["POST"]
)
def ssh_test():

    data = request.get_json(silent=True)

    if not isinstance(data, dict):

        return jsonify({

            "success": False,

            "message": "Invalid request"

        }), 400

    target = str(
        data.get("ip_address", "")
    ).strip()

    if not valid_lab_address(target):

        return jsonify({

            "success": False,

            "message": "Enter a valid private lab IPv4 address"

        }), 400

    started = time.perf_counter()

    try:

        with socket.create_connection(
            (target, 22),
            timeout=4
        ) as connection:

            latency = round(
                (time.perf_counter() - started) * 1000,
                2
            )

            banner = ""

            received = b""

            deadline = time.monotonic() + 3

            while time.monotonic() < deadline:

                connection.settimeout(
                    max(
                        deadline - time.monotonic(),
                        0.1
                    )
                )

                try:

                    chunk = connection.recv(256)

                except socket.timeout:

                    break

                if not chunk:

                    break

                received += chunk

                for line in received.splitlines():

                    if line.startswith(b"SSH-"):

                        banner = line.decode(
                            "utf-8",
                            errors="replace"
                        )

                        break

                if banner or len(received) >= 2048:

                    break

            detected = banner.startswith("SSH-")

            return jsonify({

                "success": True,

                "target": target,

                "port": 22,

                "reachable": True,

                "ssh_detected": detected,

                "latency_ms": latency,

                "server_response": (
                    banner or "No SSH identification received"
                ),

                "login_verified": False,

                "status": (

                    "SSH service detected"

                    if detected

                    else "Port reachable - SSH not verified"

                )

            })

    except OSError as error:

        return jsonify({

            "success": True,

            "target": target,

            "port": 22,

            "reachable": False,

            "ssh_detected": False,

            "latency_ms": None,

            "server_response": str(error),

            "login_verified": False,

            "status": "SSH connection unavailable"

        })


# ==========================================
# REGISTER HARDWARE, IDE AND MODEL ROUTES
# ==========================================

register_extra_routes(workstation_bp)