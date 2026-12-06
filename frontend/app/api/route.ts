import { NextRequest } from "next/server";
import { proxyRequestToBackend } from "@/lib/proxy";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

export async function GET(request: NextRequest) {
  return proxyRequestToBackend(request, []);
}

export async function POST(request: NextRequest) {
  return proxyRequestToBackend(request, []);
}

