const staticExport = process.env.NEXT_STATIC_EXPORT === 'true';

if (staticExport && !process.env.NEXT_PUBLIC_API_URL) {
  throw new Error('NEXT_PUBLIC_API_URL is required when NEXT_STATIC_EXPORT=true');
}

/** @type {import('next').NextConfig} */
const nextConfig = {
  turbopack: { root: __dirname },
  ...(staticExport
    ? {
        output: 'export',
        images: { unoptimized: true },
        trailingSlash: true,
      }
    : {}),
};

module.exports = nextConfig;
