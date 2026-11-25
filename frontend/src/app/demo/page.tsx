import type { Metadata } from "next";
import { DemoChat } from "./DemoChat";

export const metadata: Metadata = {
  title: "Trail Supply Shop Demo | Chatrio",
  description: "Chat with a sample store, compare gear, and preview a checkout in Chatrio.",
};

export default function DemoPage() {
  return <DemoChat />;
}
