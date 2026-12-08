// CCS 12.8 DSS arguments: serial-pinned ccxml and timer.out (C28x word addressing).
importPackage(Packages.com.ti.ccstudio.scripting.environment);
var env = ScriptingEnvironment.instance(), server = env.getServer("DebugServer.1"), cpu;
env.setScriptTimeout(90000);
function read(register, bits) { return Number(cpu.memory.readData(1, register, bits)); }
function snapshot() {
    var counts = [];
    for (var i = 0; i < 3; ++i) {
        var base = 0xc00 + 8 * i;
        var symbol = "cpuTimer" + i + "IntCount";
        var count = Number(cpu.expression.evaluate(symbol));
        var period = read(base + 2, 32), control = read(base + 4, 16);
        print(symbol + "=" + count + " PRD=" + period + " TIM=" + read(base, 32) +
              " TCR=0x" + control.toString(16));
        if (period !== 120000000 * (1 << i) - 1 || !(control & 0x4000))
            throw Error("Unexpected CPU timer configuration");
        counts.push(count);
    }
    return counts;
}
try {
    server.setConfig(arguments[0]);
    cpu = server.openSession(".*/C28xx_CPU1$");
    cpu.target.connect();
    cpu.target.halt();
    if (read(0x5d008, 32) !== 0x72580) throw Error("Unexpected PARTIDL");
    cpu.memory.loadProgram(arguments[1]);
    cpu.memory.verifyProgram(arguments[1]);
    cpu.target.restart();
    cpu.target.runAsynch();
    java.lang.Thread.sleep(700);
    cpu.target.halt();
    var before = snapshot();
    cpu.target.runAsynch();
    // Wait for the longest interrupt period on the attached board clock.
    java.lang.Thread.sleep(10000);
    cpu.target.halt();
    var after = snapshot();
    for (var i = 0; i < 3; ++i)
        if (after[i] <= before[i]) throw Error("Timer " + i + " did not advance");
    print("PASS timer interrupts and peripheral register readback");
} finally {
    try { if (cpu && cpu.target.isConnected()) cpu.target.disconnect(); }
    finally { server.stop(); }
}
