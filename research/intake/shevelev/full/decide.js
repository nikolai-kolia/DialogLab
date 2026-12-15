async(id,notes,changes={})=>{
 const code='T'+String(id).padStart(2,'0');store('R'+code,[notes,changes]);
 const o=await tools.exec_command({cmd:"python research/intake/shevelev/full/replay.py save "+code+" <<'DONE'\n"+JSON.stringify({notes,changes})+"\nDONE",workdir:"/workspace/DialogLab"});text(o.output.slice(-400));
}
