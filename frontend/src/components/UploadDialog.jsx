import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import { api, errorText } from "@/lib/api";

export const UploadDialog = () => {
  const navigate = useNavigate();
  const [files, setFiles] = useState([]);
  const [sent, setSent] = useState(null);
  const [error, setError] = useState("");
  const submit = async (e) => {
    e.preventDefault();
    if (!files.length) return setError("Add at least one file.");
    const body = new FormData(e.currentTarget);
    files.forEach((f) => body.append("files", f));
    setError(""); setSent(0);
    try {
      const { data } = await api.post("/claims", body, { onUploadProgress: (p) => setSent(p.total ? (100 * p.loaded) / p.total : 50) });
      navigate(`/claims/${data.id}`);
    } catch (err) { setError(errorText(err)); setSent(null); }
  };
  return (
    <Dialog>
      <DialogTrigger asChild><Button data-testid="new-claim-button"><Upload /> New claim</Button></DialogTrigger>
      <DialogContent>
        <DialogHeader><DialogTitle>New claim</DialogTitle><DialogDescription>Add all the papers for one claim. PDFs and phone photos both work, in English or Hindi.</DialogDescription></DialogHeader>
        <form onSubmit={submit} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div><Label htmlFor="cid">Claim number</Label><Input id="cid" name="claim_id" required maxLength={60} data-testid="upload-claim-id" /></div>
            <div><Label htmlFor="pol">Policy number</Label><Input id="pol" name="policy_number" required minLength={3} placeholder="STH2400074" data-testid="upload-policy-number" /></div>
          </div>
          <div><Label htmlFor="net">Is the hospital in Starr's network?</Label><select id="net" name="network" className="mt-1 h-10 w-full rounded-md border bg-card px-3 text-sm" data-testid="upload-network"><option value="unknown">Look it up from the hospital</option><option value="yes">Yes</option><option value="no">No</option></select></div>
          <label onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); setFiles([...files, ...e.dataTransfer.files]); }} className="block cursor-pointer rounded-md border-2 border-dashed border-input p-6 text-center text-sm transition-colors hover:border-primary hover:bg-accent/50">
            <span className="font-medium">Choose files</span> or drop them here
            <input type="file" multiple accept=".pdf,image/*" className="sr-only" onChange={(e) => setFiles([...files, ...e.target.files])} data-testid="upload-files-input" />
          </label>
          {files.length > 0 && <ul className="max-h-32 overflow-y-auto text-sm" data-testid="upload-file-list">{files.map((f, i) => <li key={i} className="flex justify-between py-0.5"><span className="truncate">{f.name}</span><button type="button" className="text-muted-foreground hover:text-destructive" onClick={() => setFiles(files.filter((_, j) => j !== i))} data-testid={`remove-file-${i}`}>Remove</button></li>)}</ul>}
          {sent !== null && <Progress value={sent} />}
          {error && <p role="alert" className="text-sm text-destructive" data-testid="upload-error">{error}</p>}
          <Button type="submit" className="w-full" disabled={sent !== null} data-testid="upload-submit">{sent !== null ? "Uploading…" : "Upload and read"}</Button>
        </form>
      </DialogContent>
    </Dialog>
  );
};
