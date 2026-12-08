importPackage(Packages.com.ti.ccstudio.scripting.environment);

// CCS 12.8 DSS (Rhino). Read PARTIDL before each operation as an on-wire delimiter.
var env = ScriptingEnvironment.instance();
env.setScriptTimeout(15000);
var server = env.getServer("DebugServer.1");
var cpu;
var wasRunning = null;
var breakpointId = null;

function log(message) { print(java.time.Instant.now().toString() + " " + message); }
function hex(value) { return "0x" + Number(value).toString(16); }
function mark(name) {
    var value = Number(cpu.memory.readData(1, 0x5d008, 32));
    if (value !== 0x72580) throw new Error("Unexpected reference PARTIDL: " + hex(value));
    log("MARK " + name);
}
function pc() { return Number(cpu.memory.readRegister("PC")); }

try {
    server.setConfig(arguments[0]);
    cpu = server.openSession(".*/C28xx_CPU1$");
    if (Number(cpu.expression.evaluate("ProbeReferenceCheck()")) !== 280039)
        throw new Error("Unexpected GEL");
    cpu.options.setBoolean("HaltOnConnect", false);
    cpu.target.connect();
    wasRunning = !cpu.target.isHalted();
    log("Connected, running=" + wasRunning);
    if (wasRunning) cpu.target.halt();

    mark("read-registers");
    var before = pc();
    var acc = Number(cpu.memory.readRegister("ACC"));
    log("PC=" + hex(before) + " ACC=" + hex(acc) + " SP=" + hex(cpu.memory.readRegister("SP")));

    mark("write-register-same-value");
    cpu.memory.writeRegister("ACC", acc);
    if (Number(cpu.memory.readRegister("ACC")) !== acc) throw new Error("ACC readback failed");
    log("ACC readback=" + hex(acc));

    mark("read-block");
    var words = cpu.memory.readData(1, 0x5d008, 16, 5);
    var values = [];
    for (var i = 0; i < words.length; i++) values.push(hex(words[i]));
    log("DEVCFG words=" + values.join(","));

    mark("assembly-step");
    cpu.target.asmStep.into();
    log("Step halted=" + cpu.target.isHalted() + " PC=" + hex(pc()));

    mark("hardware-breakpoint-add");
    var types = cpu.breakpoint.getTypes();
    var index = -1;
    for (var j = 0; j < types.length; ++j) if (String(types[j]) === "AET") index = j;
    if (index < 0) throw new Error("AET unavailable");
    var props = cpu.breakpoint.createProperties(index);
    props.setString("Hardware Configuration.Type", "Breakpoint");
    props.setString("Hardware Configuration.Type.Location", hex(before));
    breakpointId = cpu.breakpoint.add(props);
    log("AET id=" + breakpointId + " location=" + hex(before));

    mark("run-to-breakpoint");
    cpu.target.runAsynch();
    var deadline = java.lang.System.nanoTime() + 1000000000;
    while (!cpu.target.isHalted() && java.lang.System.nanoTime() < deadline)
        java.lang.Thread.sleep(10);
    var stopped = cpu.target.isHalted();
    if (!stopped) cpu.target.halt();
    var after = pc();
    log("Stopped before timeout=" + stopped + " PC=" + hex(after) +
        " at requested address=" + (stopped && after === before));

    mark("hardware-breakpoint-remove");
    cpu.breakpoint.remove(breakpointId);
    breakpointId = null;
    mark("stack-read");
    var sp = Number(cpu.memory.readRegister("SP"));
    if (sp < 0x402 || sp >= 0x7f8) throw new Error("SP outside reference M1 SRAM");
    var address = sp - 1;
    var original = Number(cpu.memory.readData(1, address, 16));
    log("Stack address=" + hex(address) + " value=" + hex(original));
    mark("stack-write-same-value");
    cpu.memory.writeData(1, address, original, 16);
    if (Number(cpu.memory.readData(1, address, 16)) !== original)
        throw new Error("Stack word readback failed");
    log("Stack readback=" + hex(original));

    mark("watchpoint-add");
    props = cpu.breakpoint.createProperties(index);
    props.setString("Hardware Configuration.Type", "Watchpoint");
    props.setString("Hardware Configuration.Type.Trigger Type.Location", hex(sp));
    props.setString("Hardware Configuration.Type.Trigger Type.Memory", "Write");
    breakpointId = cpu.breakpoint.add(props);
    log("AET write watchpoint id=" + breakpointId + " address=" + hex(sp));
    mark("run-to-watchpoint");
    cpu.target.runAsynch();
    deadline = java.lang.System.nanoTime() + 1000000000;
    while (!cpu.target.isHalted() && java.lang.System.nanoTime() < deadline)
        java.lang.Thread.sleep(10);
    stopped = cpu.target.isHalted();
    if (!stopped) cpu.target.halt();
    log("Watchpoint run stopped before timeout=" + stopped + " PC=" + hex(pc()));
    mark("watchpoint-remove");
    cpu.breakpoint.remove(breakpointId);
    breakpointId = null;
    mark("restore-state");
} finally {
    try {
        if (cpu && cpu.target.isConnected()) {
            try {
                if (breakpointId !== null) {
                    if (!cpu.target.isHalted()) cpu.target.halt();
                    cpu.breakpoint.remove(breakpointId);
                }
            } finally {
                if (wasRunning === true && cpu.target.isHalted()) cpu.target.runAsynch();
                if (wasRunning === false && !cpu.target.isHalted()) cpu.target.halt();
                log("Before disconnect, running=" + !cpu.target.isHalted());
                cpu.target.disconnect();
            }
        }
    } finally { server.stop(); }
}
log("Completed reference read");
