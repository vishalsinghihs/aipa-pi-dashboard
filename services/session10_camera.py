"""Camera adapters; no device access until the operator requests a preview."""
from pathlib import Path
import errno
import os
import sys
import cv2

class CameraError(RuntimeError):
    def __init__(self,code,message):
        super().__init__(message);self.code=code

def device_list():
    devices=[]
    for p in sorted(Path('/dev').glob('video[0-9]*'),key=lambda p:int(p.name[5:]) if p.name[5:].isdigit() else 999):
        if not p.name[5:].isdigit():continue
        try:name=(Path('/sys/class/video4linux')/p.name/'name').read_text().strip()
        except OSError:name='Video device'
        devices.append(dict(index=int(p.name[5:]),name=f'{p.name} · {name}'))
    return devices

def v4l2_check(index):
    """Check Linux node capabilities; avoid attempting codec/metadata nodes."""
    if not sys.platform.startswith('linux'):return
    import fcntl,struct
    path=f'/dev/video{index}'
    fd=None
    try:
        fd=os.open(path,os.O_RDWR|os.O_NONBLOCK)
        buf=bytearray(104)
        fcntl.ioctl(fd,0x80685600,buf,True)  # VIDIOC_QUERYCAP (struct v4l2_capability)
        caps,device_caps=struct.unpack_from('=II',buf,84)
        cap=device_caps if caps&0x80000000 else caps
        if not cap&0x00001001:raise CameraError('unsupported','Selected video node is not a capture camera (codec/metadata node). Select the USB camera or CSI backend.')
    except OSError as e:
        mapping={errno.EBUSY:('busy','Camera busy. Close the other camera process first.'),
                 errno.EACCES:('permission','Permission denied for video device. Check the Pi user/video group.'),
                 errno.ENOENT:('missing','Selected camera device does not exist. Check USB cable or CSI camera setup.'),
                 errno.ENOTTY:('unsupported','Selected device does not support V4L2 video capture.')}
        code,msg=mapping.get(e.errno,('error',f'Unable to query video device (errno {e.errno}).'))
        raise CameraError(code,msg) from e
    finally:
        if fd is not None:os.close(fd)

class USBCapture:
    def __init__(self,index):
        v4l2_check(index)
        self.cap=cv2.VideoCapture(index,cv2.CAP_V4L2) if sys.platform.startswith('linux') else cv2.VideoCapture(index)
        if not self.cap.isOpened():
            self.cap.release()
            raise CameraError('busy_or_unavailable','Could not open camera; it may be busy or the driver/format unsupported. See troubleshooting.')
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH,640);self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT,480)
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE,1)
    def read(self):return self.cap.read()
    def release(self):self.cap.release()

class CSICapture:
    def __init__(self,index):
        try:from picamera2 import Picamera2
        except ImportError as e:raise CameraError('unsupported','CSI backend unavailable: Picamera2/libcamera must be available in the project Pi environment.') from e
        self.cam=None
        try:
            if index>=len(Picamera2.global_camera_info()):raise CameraError('missing','No CSI camera at this index. Check the ribbon and rpicam-hello --list-cameras.')
            self.cam=Picamera2(index)
            # Picamera2 RGB888 is BGR byte order for OpenCV.
            self.cam.configure(self.cam.create_preview_configuration(main={'size':(640,480),'format':'RGB888'}))
            self.cam.start()
        except Exception as e:
            self.release()
            if isinstance(e,CameraError):raise
            msg=str(e).lower()
            if any(s in msg for s in ('busy','in use','acquire','resource')):raise CameraError('busy','CSI camera busy or could not be acquired; close other previews.') from e
            raise CameraError('unsupported','CSI camera open failed. Check camera compatibility and libcamera configuration.') from e
    def read(self):
        frame=self.cam.capture_array()
        return frame is not None,frame
    def release(self):
        if self.cam is not None:
            try:self.cam.stop()
            except Exception:pass
            # close() failure must propagate; the worker must not report a release.
            self.cam.close()
            self.cam=None

def open_capture(backend,index):
    if backend=='usb':return USBCapture(index)
    if backend=='csi':return CSICapture(index)
    raise CameraError('unsupported','Unsupported camera backend.')
