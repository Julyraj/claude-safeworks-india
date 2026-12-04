/* A disconnected revisit may show only an unconfirmed-status notice. Live permit data is never cached. */
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) =>
  event.waitUntil(self.clients.claim()),
);
self.addEventListener("fetch", (event) => {
  if (
    event.request.mode !== "navigate" ||
    !new URL(event.request.url).pathname.startsWith("/q/permit/")
  )
    return;
  event.respondWith(
    fetch(event.request).catch(
      () =>
        new Response(
          '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>SafeWorks – permit status</title><main style="max-width:35rem;margin:3rem auto;padding:1rem;font:1.2rem system-ui"><h1>SafeWorks</h1><p>Live permit status cannot be confirmed.</p><p lang="hi">परमिट की वर्तमान स्थिति की पुष्टि नहीं हो सकी।</p><p lang="ta">அனுமதியின் தற்போதைய நிலையை உறுதிசெய்ய முடியவில்லை.</p><p lang="kn">ಪರವಾನಗಿಯ ಪ್ರಸ್ತುತ ಸ್ಥಿತಿ ದೃಢೀಕರಿಸಲಾಗಿಲ್ಲ.</p><a href="">Refresh · पुनः प्रयास · மீண்டும் முயல்க · ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ</a></main></html>',
          {
            headers: {
              "Content-Type": "text/html; charset=utf-8",
              "Cache-Control": "no-store",
            },
          },
        ),
    ),
  );
});
