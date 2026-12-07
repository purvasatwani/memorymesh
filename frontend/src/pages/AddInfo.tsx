import React from "react";
import { IngestPanel } from "../Ingest";
export default function AddInfo() {
  return <div className="space-y-4"><h1 className="font-display text-2xl font-semibold">Add information</h1>
    <p className="max-w-2xl text-mute">Every statement is parsed, matched to an entity and attribute, compared with what is already known, and given a decision with an explanation. Use <b>Preview</b> to see the decision without storing anything.</p>
    <IngestPanel /></div>;
}
