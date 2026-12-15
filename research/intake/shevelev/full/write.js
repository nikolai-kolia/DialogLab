async(mode,id,lines)=>{
 const code='T'+String(id).padStart(2,'0');store(mode+code,lines);
 const o=await tools.exec_command({cmd:"python research/intake/shevelev/full/capture.py save "+mode+" "+code+" <<'DONE'\n"+lines+"\nDONE",workdir:"/workspace/DialogLab"});text(o.output.slice(-500));
}
