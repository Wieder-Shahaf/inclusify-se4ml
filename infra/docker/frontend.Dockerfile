# Inclusify Frontend Dockerfile
# Multi-stage build for Next.js application with standalone output

# ============================================
# Stage 1: Dependencies - Install npm packages
# ============================================
FROM node:22-slim AS deps

# The repo is an npm workspace (root package.json workspaces: ["frontend"]).
# `npm ci` against the root package-lock.json resolves the exact tree CI
# tests — most frontend deps land nested at frontend/node_modules (this
# lockfile doesn't hoist them; that's the resolution npm already commits),
# with a handful of platform-specific optionals hoisted to the top-level
# node_modules. Later stages must copy BOTH.
WORKDIR /repo

COPY package.json package-lock.json ./
COPY frontend/package.json frontend/

RUN npm ci

# ============================================
# Stage 2: Development - Hot-reload enabled
# ============================================
# Kept flat at /app (not the /repo/frontend nesting below): docker-compose.yml
# bind-mounts ./frontend straight onto /app for hot-reload, so this stage's
# layout must stay exactly what that mount expects.
FROM node:22-slim AS development

WORKDIR /app

# Copy dependencies from deps stage — the nested copy lands on top of the
# hoisted one, flattening both into a single ./node_modules (matching how a
# standalone `npm install` in frontend/ would have laid it out).
COPY --from=deps /repo/node_modules ./node_modules
COPY --from=deps /repo/frontend/node_modules ./node_modules

# Copy application code
COPY frontend/ .

# In dev mode with volume mounts, run as root to avoid permission issues
# Production stage still uses non-root user for security

EXPOSE 3000

ENV PORT=3000 \
    HOSTNAME="0.0.0.0"

# Development with hot-reload
CMD ["npm", "run", "dev"]

# ============================================
# Stage 3: Builder - Build Next.js application
# ============================================
FROM node:22-slim AS builder

WORKDIR /repo

# Copy dependencies from deps stage — top-level hoisted node_modules plus the
# nested frontend/node_modules npm ci actually resolved most deps into.
COPY --from=deps /repo/node_modules ./node_modules
COPY --from=deps /repo/package.json /repo/package-lock.json ./

# Copy application code
COPY frontend/ ./frontend/
COPY --from=deps /repo/frontend/node_modules ./frontend/node_modules

WORKDIR /repo/frontend

# Disable telemetry during build
ENV NEXT_TELEMETRY_DISABLED=1

# Accept NEXT_PUBLIC vars as build args (Next.js inlines them at build time)
ARG NEXT_PUBLIC_API_URL=""
ENV NEXT_PUBLIC_API_URL=${NEXT_PUBLIC_API_URL}

# Build the application
RUN npm run build

# ============================================
# Stage 4: Runtime - Production optimized (standalone output)
# ============================================
# Alpine base: the standalone output is pure JS (no sharp/native modules),
# so musl is safe and shaves ~90MB off the slim (Debian) base.
FROM node:22-alpine AS runtime

WORKDIR /app

ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=3000 \
    HOSTNAME="0.0.0.0"

# Create non-root user (BusyBox adduser — not Debian useradd)
RUN addgroup -g 1001 nextjs \
    && adduser -u 1001 -G nextjs -s /bin/sh -D nextjs

# The workspace root package-lock.json (builder stage) is what makes Next
# detect the monorepo root at build time, so `output: standalone` mirrors
# the workspace layout: server.js lands under frontend/ with hoisted deps
# as a sibling node_modules. Static/public assets nest the same way and
# must be copied explicitly (standalone never includes them, PITFALL #3).
COPY --from=builder --chown=nextjs:nextjs /repo/frontend/.next/standalone ./
COPY --from=builder --chown=nextjs:nextjs /repo/frontend/.next/static ./frontend/.next/static
COPY --from=builder --chown=nextjs:nextjs /repo/frontend/public ./frontend/public

USER nextjs

WORKDIR /app/frontend

EXPOSE 3000

CMD ["node", "server.js"]
