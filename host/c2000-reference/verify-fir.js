// CCS 12.8 DSS. Parameters: serial-pinned ccxml, FIR executable, output CSV.
importPackage(Packages.com.ti.ccstudio.scripting.environment);
var env = ScriptingEnvironment.instance();
env.setScriptTimeout(90000);
var server = env.getServer("DebugServer.1"), cpu, csv;
function addr(name) { return Number(cpu.expression.evaluate("(unsigned long)&" + name)); }
function word(name) { return Number(cpu.memory.readData(1, addr(name), 16)); }
function real(bits) { return java.lang.Float.intBitsToFloat(Number(bits) | 0); }
try {
    server.setConfig(arguments[0]);
    cpu = server.openSession(".*/C28xx_CPU1$");
    cpu.target.connect();
    cpu.target.halt();
    if (Number(cpu.memory.readData(1, 0x5d008, 32)) !== 0x72580) throw Error("Unexpected target");
    cpu.memory.loadProgram(arguments[1]);
    cpu.memory.verifyProgram(arguments[1]);
    cpu.target.restart();
    cpu.target.runAsynch();
    java.lang.Thread.sleep(600);
    cpu.target.halt();
    var pass = word("pass"), fail = word("fail");
    print("pass=" + pass + " fail=" + fail);
    for each (var reg in ["PC", "SP", "ACC", "ST1"])
        print(reg + "=0x" + Number(cpu.memory.readRegister(reg)).toString(16));
    print("PARTIDL=0x" + Number(cpu.memory.readData(1, 0x5d008, 32)).toString(16));
    print("test_output word address=0x" + addr("test_output").toString(16));
    var output = cpu.memory.readData(1, addr("test_output"), 32, 512);
    var golden = cpu.memory.readData(1, addr("test_golden"), 32, 512);
    csv = new java.io.PrintWriter(arguments[2]);
    csv.println("sample,output,golden,error");
    var maxErr = 0;
    for (var i = 0; i < 512; ++i) {
        var actual = real(output[i]), expected = real(golden[i]);
        var error = Math.abs(actual - expected);
        maxErr = Math.max(maxErr, error);
        csv.println([i, actual, expected, error].join(","));
    }
    if (pass !== 512 || fail !== 0 || !(maxErr < 1e-6)) throw Error("FIR validation failed: " + maxErr);
    print("PASS 512 samples, max absolute error=" + maxErr);
} finally {
    if (csv) csv.close();
    try { if (cpu && cpu.target.isConnected()) cpu.target.disconnect(); }
    finally { server.stop(); }
}
