import json
import platform
import subprocess


def size_gb(value):

    if value is None:
        return "-"

    return round(int(value) / (1024 ** 3), 2)


def windows_storage():

    script = r"""
    $ErrorActionPreference = 'Stop'
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8

    $disks = @(Get-Disk | Select-Object `
        Number, FriendlyName, BusType, Size, IsBoot, IsSystem)

    $volumes = @(Get-Volume | Select-Object `
        DriveLetter, FileSystemLabel, FileSystem, Size, SizeRemaining)

    @{
        disks = $disks
        volumes = $volumes
    } | ConvertTo-Json -Depth 5 -Compress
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
        timeout=20,
        check=True
    )

    data = json.loads(result.stdout.strip())

    devices = []
    volumes = []

    for disk in data.get("disks", []):

        bus_types = {
            7: "USB",
            11: "SATA",
            12: "SD",
            13: "MMC",
            17: "NVMe"
        }

        bus = disk.get("BusType")

        device = {
            "device": disk.get("FriendlyName") or "Unknown",
            "path": f"Disk {disk.get('Number')}",
            "type": bus_types.get(bus, str(bus)),
            "capacity": size_gb(disk.get("Size")),
            "system_disk": bool(
                disk.get("IsBoot") or disk.get("IsSystem")
            )
        }

        devices.append(device)

    for volume in data.get("volumes", []):

        letter = volume.get("DriveLetter")

        volumes.append({
            "path": f"{letter}:" if letter else "-",
            "label": volume.get("FileSystemLabel") or "-",
            "filesystem": volume.get("FileSystem") or "-",
            "capacity": size_gb(volume.get("Size")),
            "available": size_gb(
                volume.get("SizeRemaining")
            )
        })

    return {
        "devices": devices,
        "volumes": volumes
    }


def linux_storage():

    result = subprocess.run(
        [
            "lsblk",
            "-J",
            "-b",
            "-o",
            "NAME,PATH,TYPE,SIZE,TRAN,RM,FSTYPE,LABEL,MOUNTPOINTS,MODEL,FSAVAIL"
        ],
        capture_output=True,
        text=True,
        timeout=15,
        check=True
    )

    data = json.loads(result.stdout)

    devices = []
    volumes = []

    def contains_system(node):

        mountpoints = node.get("mountpoints") or []

        if "/" in mountpoints:
            return True

        return any(
            contains_system(child)
            for child in node.get("children", [])
        )

    def process(node):

        if node.get("type") == "disk":

            transport = node.get("tran")

            if node.get("name", "").startswith("mmcblk"):
                transport = "SD/MMC"

            devices.append({
                "device": (
                    node.get("model") or
                    node.get("name") or
                    "Unknown"
                ),
                "path": node.get("path"),
                "type": transport or "Unknown",
                "capacity": size_gb(node.get("size")),
                "system_disk": contains_system(node)
            })

        if node.get("fstype") or node.get("type") == "part":

            volumes.append({
                "path": node.get("path"),
                "label": node.get("label") or "-",
                "filesystem": node.get("fstype") or "-",
                "capacity": size_gb(node.get("size")),
                "available": size_gb(node.get("fsavail"))
            })

        for child in node.get("children", []):

            process(child)

    for device in data.get("blockdevices", []):

        process(device)

    return {
        "devices": devices,
        "volumes": volumes
    }


def inspect_storage():

    system = platform.system()

    if system == "Windows":
        return windows_storage()

    if system == "Linux":
        return linux_storage()

    raise RuntimeError("Unsupported operating system")