import struct, sys
from minidump.minidumpfile import MinidumpFile

path = sys.argv[1]
mf = MinidumpFile.parse(path)
rec = mf.exception.exception_records[0]
er = rec.ExceptionRecord
print("thread", rec.ThreadId, "code", er.ExceptionCode.name, "addr", hex(er.ExceptionAddress),
      "info", [hex(x) for x in er.ExceptionInformation])
mods = sorted([(m.baseaddress, m.baseaddress + m.size, m.name) for m in mf.modules.modules])

def resolve(addr):
    for b, e, n in mods:
        if b <= addr < e:
            return f"{n.split(chr(92))[-1]}+{hex(addr - b)}"
    return None

print("fault:", resolve(er.ExceptionAddress) or hex(er.ExceptionAddress))
raw = open(path, "rb").read()
loc = rec.ThreadContext
ctx = raw[loc.Rva: loc.Rva + loc.DataSize]
rip = struct.unpack_from("<Q", ctx, 0xF8)[0]
rsp = struct.unpack_from("<Q", ctx, 0x98)[0]
rbp = struct.unpack_from("<Q", ctx, 0xA0)[0]
print("rip", hex(rip), resolve(rip), "rsp", hex(rsp), "rbp", hex(rbp))
th = next((t for t in mf.threads.threads if t.ThreadId == rec.ThreadId), None)
stack = th.Stack
mem = raw[stack.Rva: stack.Rva + stack.DataSize]
base = stack.StartOfMemoryRange
print("stack", hex(base), len(mem))
vals = struct.unpack("<%dQ" % (len(mem)//8), mem[:len(mem)//8*8])
start = max(0, (rsp - base)//8)
print("--- return candidates ---")
count = 0
for i in range(start, len(vals)):
    r = resolve(vals[i])
    if r:
        print(hex(base + i*8), "->", r)
        count += 1
        if count >= 50:
            break

