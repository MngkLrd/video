"""Embed the existing Clipper C mark into both PE executables and the Qt window.
Standard-library only; called by the Windows build after linking.
"""
import ctypes
from ctypes import wintypes
import math
from pathlib import Path
import struct
import sys
import zlib

def chunk(tag, data):
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag+data)&0xffffffff)

def png(size):
    # 4x supersampling of the same rounded blue tile and C mark as ui/clipper.svg.
    raw=bytearray()
    for y in range(size):
        raw.append(0)
        for x in range(size):
            acc=[0,0,0,0]
            for sy in range(4):
                for sx in range(4):
                    px=(x+(sx+.5)/4)*64/size
                    py=(y+(sy+.5)/4)*64/size
                    rx=max(17-px,px-47,0); ry=max(17-py,py-47,0)
                    if rx*rx+ry*ry>14*14:continue
                    dist=math.hypot(px-32,py-32)
                    mark=(14<=dist<=22 and abs(math.atan2(py-32,px-32))>=.75) or min(math.hypot(px-43.5,py-19.5),math.hypot(px-43.5,py-44.5))<=4
                    rgb=(20,38,62) if mark else (128,173,247)
                    for i,v in enumerate(rgb):acc[i]+=v
                    acc[3]+=1
            a=acc[3]
            raw.extend([round(acc[i]/a) if a else 0 for i in range(3)]+[round(a*255/16)])
    return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",size,size,8,6,0,0,0))+chunk(b"IDAT",zlib.compress(raw,9))+chunk(b"IEND",b"")

def embed(path, images, group):
    k=ctypes.WinDLL("kernel32",use_last_error=True)
    k.BeginUpdateResourceW.argtypes=[wintypes.LPCWSTR,wintypes.BOOL]
    k.BeginUpdateResourceW.restype=wintypes.HANDLE
    k.UpdateResourceW.argtypes=[wintypes.HANDLE,ctypes.c_void_p,ctypes.c_void_p,wintypes.WORD,ctypes.c_void_p,wintypes.DWORD]
    k.UpdateResourceW.restype=wintypes.BOOL
    k.EndUpdateResourceW.argtypes=[wintypes.HANDLE,wintypes.BOOL]
    k.EndUpdateResourceW.restype=wintypes.BOOL
    h=k.BeginUpdateResourceW(str(path),False)
    if not h:raise ctypes.WinError(ctypes.get_last_error())
    def update(kind,ident,data):
        buf=ctypes.create_string_buffer(data)
        if not k.UpdateResourceW(h,kind,ident,0,buf,len(data)):raise ctypes.WinError(ctypes.get_last_error())
    try:
        for i,(_,data) in enumerate(images,1):update(3,i,data)
        update(14,1,group)
    except BaseException:
        k.EndUpdateResourceW(h,True)
        raise
    if not k.EndUpdateResourceW(h,False):raise ctypes.WinError(ctypes.get_last_error())

def main():
    out=Path(sys.argv[1])
    images=[(s,png(s)) for s in (16,24,32,48,64,256)]
    header=struct.pack("<HHH",0,1,len(images))
    offset=6+16*len(images); entries=[]; groups=[]
    for i,(size,data) in enumerate(images,1):
        dim=size%256
        entries.append(struct.pack("<BBBBHHII",dim,dim,0,0,1,32,len(data),offset))
        groups.append(struct.pack("<BBBBHHIH",dim,dim,0,0,1,32,len(data),i))
        offset+=len(data)
    (out/"Clipper.ico").write_bytes(header+b"".join(entries)+b"".join(data for _,data in images))
    for name in ("ClipperNative.exe","ClipperStudio.exe"):
        embed(out/name,images,header+b"".join(groups))
        print("Icon embedded:",name,flush=True)

if __name__=="__main__":main()
