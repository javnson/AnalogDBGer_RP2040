importPackage(Packages.com.ti.ccstudio.scripting.environment);

var env = ScriptingEnvironment.instance();
env.setScriptTimeout(20000);
var server = env.getServer("DebugServer.1");
var cpu;
var resume = false;

function log(message) {
    print(java.time.Instant.now().toString() + " " + message);
}
function readId(name, address, width) {
    java.lang.Thread.sleep(220);
    var value = Number(cpu.memory.readData(1, address, width));
    log(name + " @ 0x" + address.toString(16) + " = 0x" + value.toString(16));
}

try {
    server.setConfig(arguments[0]);
    cpu = server.openSession(".*/C28xx_CPU1$");
    if (Number(cpu.expression.evaluate("ProbeReferenceCheck()")) !== 280039)
        throw new Error("Reference GEL verification failed");
    cpu.options.setBoolean("HaltOnConnect", false);
    log("Connect with HaltOnConnect=false");
    cpu.target.connect();
    var halted = cpu.target.isHalted();
    log("Connected, halted=" + halted);
    if (!halted) {
        cpu.target.halt();
        resume = true;
    }
    java.lang.Thread.sleep(220);
    log("PC=0x" + Number(cpu.memory.readRegister("PC")).toString(16));
    readId("PARTIDL", 0x5d008, 32);
    readId("PARTIDH", 0x5d00a, 32);
    readId("REVID", 0x5d00c, 16);
} finally {
    try {
        if (cpu && cpu.target.isConnected()) {
            if (resume) cpu.target.runAsynch();
            log("Before disconnect, halted=" + cpu.target.isHalted());
            cpu.target.disconnect();
        }
    } finally {
        server.stop();
    }
}

log("Completed reference read");
