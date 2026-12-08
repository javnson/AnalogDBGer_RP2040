importPackage(Packages.com.ti.ccstudio.scripting.environment);
var env=ScriptingEnvironment.instance();env.setScriptTimeout(120000);
var server=env.getServer("DebugServer.1"),cpu;
try{
 server.setConfig(arguments[0]);cpu=server.openSession(".*/C28xx_CPU1$");
 if(Number(cpu.expression.evaluate("ProbeReferenceCheck()"))!==280039)throw Error("Wrong GEL");
 cpu.options.setBoolean("HaltOnConnect",false);
 cpu.target.connect();cpu.target.halt();
 function read(addr){return Number(cpu.memory.readData(1,addr,16));}
 if(Number(cpu.memory.readData(1,0x5d008,32))!==0x72580)throw Error("Wrong PARTIDL");
 var base=Number(arguments[2]);
 var eraseProof=arguments.length>3 && String(arguments[3])==="erase-proof";
 if(eraseProof && read(base+0x110)!==0x5844)throw Error("Original flash marker missing");
 if(eraseProof)print("Pre-erase word="+read(base+0x110).toString(16));
 print("Loading "+arguments[1]);
 cpu.memory.loadProgram(arguments[1]);cpu.memory.verifyProgram(arguments[1]);
 var sig=[eraseProof?0xa7bb:0x5844,0x5331,0x3130,0x2800,0x39c0,0xa55a];
 for(var i=0;i<sig.length;++i)if(read(base+0x110+i)!==sig[i])throw Error("Signature mismatch at "+i);
 print("Readback word="+read(base+0x110).toString(16));
 print("Signature and image verified at "+base.toString(16));
 cpu.memory.writeRegister("PC",base);cpu.target.runAsynch();
 java.lang.Thread.sleep(80);cpu.target.halt();
 var val=read(0x420),pc=Number(cpu.memory.readRegister("PC")),sp=Number(cpu.memory.readRegister("SP"));
 print("Loop PC="+pc.toString(16)+" SP="+sp.toString(16)+" word="+val.toString(16));
 if(sp!==0x420 || (val!==0x1357 && val!==0x2468) || pc<base+8 || pc>=base+0x100)throw Error("Fixture did not run");
 cpu.target.runAsynch();print("PASS fixture running");
} finally {try{if(cpu && cpu.target.isConnected())cpu.target.disconnect();}finally{server.stop();}}
