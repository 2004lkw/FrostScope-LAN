"""Human-readable detection definitions. The ID also names the measured signal.
Uppercase levels are the recommended defaults. Lowercase levels are opt-in.
"""

LEVELS = {
    "H": ("Issue", "High"),
    "M": ("Issue", "Medium"),
    "F": ("Improvement", "Medium"),
    "L": ("Improvement", "Low"),
    "I": ("Info", "Medium"),
    "N": ("Info", "Low"),
}
RULES = {}
GROUPS = {}


def group(prefix, source, family, needs, text, reference=""):
    GROUPS[prefix] = []
    for line in text.strip().splitlines():
        code, level, title, condition, steps = line.split("|")
        identity = f"{prefix}.{code}"
        if identity in RULES:
            raise ValueError("Duplicate rule " + identity)
        category, priority = LEVELS[level.upper()]
        if prefix == "http" and code.isnumeric():
            title = f"HTTP {code} · {title}"
            condition = f"The recorded HTTP status was {code}. " + condition
        rule = dict(
            id=identity,
            source=source,
            family=family,
            needs=needs,
            category=category,
            priority=priority,
            title=title,
            condition=condition,
            steps=steps,
            default=level.isupper(),
            link=reference,
        )
        RULES[identity] = rule
        GROUPS[prefix].append(rule)


group(
    "http",
    "web",
    "HTTP responses",
    "A current web response",
    """
100|n|Request continuation|Only the interim response asking for more data was recorded.|Check the request handling path for an unnecessary continue handshake. Verify the final page in the browser.
101|n|Protocol switch|A normal page request received a protocol switch.|Confirm the route is intended for a browser page. Keep the application socket and dashboard paths distinct.
102|n|Processing in progress|The server sent an interim processing response.|Check the application job queue and confirm it eventually sends a final result.
103|n|Early hints recorded|Only early resource hints were captured.|Compare the final document in browser developer tools with the server access log. Hints alone do not identify the page.
201|n|Resource created on read|The page reports that a resource was created during a read.|Check the route handler for unintended side effects. Exclude it from routine checks if a read starts work.
202|n|Work accepted|The application acknowledged pending work instead of a completed page.|Review the job queue and confirm the completion page or status view is available.
203|n|Transformed response|An intermediary indicated that the original response changed.|Compare the proxy transformation settings with the intended origin content before relying on the preview.
204|n|Empty response|The endpoint explicitly supplied no document.|Confirm whether this is a health endpoint. Give it a label that distinguishes it from the dashboard.
205|n|Reset requested|The application asked the client to clear its form or document state.|Review why the root path is handled like a form submission and correct its default route.
206|i|Partial document|A page request returned only part of the resource.|Review range handling in the cache and verify the complete document can still load.
207|n|Multiple operation results|The endpoint returns a collection of individual operation results.|Inspect per-item outcomes in the storage application. A successful envelope can contain failed operations.
208|n|Previously reported data|The response uses a status normally associated with repeated WebDAV entries.|Confirm the resource is a WebDAV endpoint and review collection bindings if items seem to disappear.
226|n|Delta response|The server reports a modified representation relative to another copy.|Check delta encoding support in the proxy and verify a fresh client receives a complete document.
300|F|Several destinations|The server requires a choice of representations or destinations.|Set a preferred representation or landing page in the application and confirm browser navigation.
304|i|Validator response without a document|The check received a cache validation result without a fresh page.|Check for a proxy reusing conditional headers and verify a fresh request can return content.
305|F|Legacy proxy redirect|The service returned a deprecated instruction to use a proxy.|Replace this redirect in the application with a normal landing page or an administrator-managed proxy policy.
400|i|Request rejected|The default page request was rejected as invalid.|Check the expected hostname and scheme against the virtual host configuration and inspect the matching application log.
401|N|Sign-in required|The website requested authentication and counts as online.|Confirm the sign-in challenge is expected. Keep restricted content behind the existing authentication policy.
402|n|Billing or entitlement response|The application used a status reserved for payment-related handling.|Check the product dashboard for a subscription or entitlement notice and verify the vendor-specific meaning.
403|N|Access restricted|The service understood the request but refused access.|Confirm the dashboard access policy with its owner. A restricted response can be the expected result.
404|i|Default page missing|The requested web path has no matching resource.|Check the configured application base path and the proxy path mapping. Restore the landing page if it moved.
405|i|Page reads unsupported|The endpoint does not accept the request method used for a page.|Verify the route is meant to serve a page. Keep write-only API routes out of the website list.
406|i|No suitable representation|The application could not select a response format.|Review content negotiation and provide a default representation for clients without a specific format preference.
407|M|Proxy sign-in requested|A proxy requested authentication before returning the application.|Check which proxy is handling the route and confirm its access policy with the network administrator.
408|M|Server request timeout|The server reported a timeout while waiting for the request.|Compare proxy read timeouts with application logs and check for congestion between the proxy and origin.
409|i|Conflicting resource state|The endpoint reports a conflict with current application state.|Check the application for an unfinished change or conflicting job and reconcile it before retrying.
410|F|Resource retired|The service explicitly reports that this resource is gone.|Confirm the retirement with its owner. Update the bookmark and remove the retired route from routine monitoring.
411|i|Length required|The service required a body length for a page read.|Review the gateway method policy and limit body-length requirements to handlers that expect request bodies.
412|i|Precondition rejected|The service rejected a precondition on the requested representation.|Review validator forwarding and stale revision checks between the gateway and application.
413|i|Request size rejected|The application reported an oversized request during a normal page check.|Compare the gateway request size accounting and any middleware that adds content before forwarding.
414|i|Address too long|The server rejected the length of the request target.|Inspect rewrite rules for repeated path prefixes or a growing return address.
415|i|Unexpected media requirement|The page route rejected the request media type.|Check whether an API-only handler is receiving page requests and separate its media validation from normal navigation.
416|i|Range rejected|The server could not serve the requested range.|Check for stale partial objects and compare the stored object length with the current origin file.
417|i|Expectation rejected|An HTTP expectation could not be fulfilled.|Review any Expect header added by a gateway and align its handling with the origin.
421|F|Misdirected request|The server says the request reached the wrong origin.|Review the default virtual host, hostname routing and upstream connection reuse.
422|i|Request content rejected|Application validation rejected the request semantics.|Check whether the landing route requires parameters intended only for a form or API client.
423|i|Resource locked|The application reports that the resource is locked.|Identify the owning editor or running synchronization job. Release the lock through the owning application.
424|M|Dependent operation failed|A prerequisite operation failed.|Find the earliest failure in the application transaction log and restore that dependency first.
425|i|Request too early|The service declined to process a request at this stage.|Check how the gateway handles early requests and whether it propagates an early-data marker incorrectly.
426|F|Protocol upgrade requested|A different protocol is required to continue.|Check the advertised upgrade and document the supported client and application URL.
428|i|Conditional request required|The service requires a condition before accepting this operation.|Review whether a write-protection policy is being applied to a read-only page.
429|M|Rate limit reached|The server reports too many requests.|Check the advertised retry interval and other monitoring clients. Reduce unnecessary duplicate checks.
431|M|Header size limit reached|The server rejected the request header size.|Review gateway-added headers for repeated entries and align header limits across the request path.
451|i|Policy restriction|The server identified a legal restriction on this resource.|Contact the service administrator for its availability policy and record the restriction for operators.
500|H|Application error|The application reported an internal failure.|Correlate the check time with the application error log and review the last deployment or configuration change.
501|M|Operation unavailable|The server does not implement the requested operation.|Confirm the intended handler supports page reads and review the method mapping in the web server.
502|H|Invalid upstream response|A gateway could not use the response from its upstream.|Check the upstream service health, protocol mapping and proxy error log at the recorded time.
503|H|Service unavailable|The application reports it cannot serve the request right now.|Check maintenance windows, available capacity and the application worker queue before retrying.
504|H|Upstream timeout|A gateway waited too long for a dependency.|Locate the slow dependency using request timings and review its queue before raising timeouts.
505|M|HTTP version rejected|The server rejected the HTTP version used for the page request.|Check the front end for HTTP/1.1 compatibility or document a required newer client.
506|M|Negotiation loop|The server reports a circular content negotiation configuration.|Check the variant list and ensure a selected representation is a concrete resource.
507|H|Storage operation failed|The service reported insufficient storage to complete the operation.|Check volume usage, quotas and free file entries on the service host. Recover capacity using its maintenance procedure.
508|H|Processing loop|The service detected a loop while processing the request.|Review nested collection bindings and recursive backend references before retrying the operation.
510|i|Extension required|The service expects an additional HTTP extension.|Check the application compatibility requirements and remove obsolete extension dependencies from the landing route.
511|M|Network sign-in intercepted the page|An intermediary requested network authentication.|Check access status on the network hosting the monitor and confirm the intended destination after sign-in.
other-server|H|Other server error|A server failure outside the listed 5xx responses was recorded.|Look up the exact status in the application or gateway documentation and correlate it with the failed request.
""",
    "https://www.iana.org/assignments/http-status-codes/http-status-codes.xhtml",
)


group(
    "wire",
    "web",
    "Response delivery",
    "A new website response with delivery metadata",
    """
no-type|l|Document type missing|A nonempty successful response omits Content-Type.|Set the media type in the application or static file mapping so clients can select the correct renderer.
invalid-type|f|Malformed media type|The declared media type is missing its type or subtype structure.|Correct the Content-Type value and keep encoding parameters after the media type.
type-conflict|F|Competing media types|More than one distinct Content-Type value arrived for a single response.|Choose one component to set Content-Type and remove the conflicting proxy override.
charset-conflict|f|Encoding declarations disagree|Content-Type specifies two different character sets.|Set the same character encoding in the origin and the proxy, then check text with accented characters.
charset-invalid|l|Unrecognized text encoding|The declared character set has no matching local decoder.|Verify that the declaration uses the intended registered encoding name. Check that the document bytes use it.
html-mismatch|f|HTML served as another format|The body begins with HTML markup but its media type identifies a different representation.|Check whether a fallback login or error page is replacing an API response without updating the type.
empty-html|F|Empty HTML document|HTTP 200 announced HTML with a body length of zero.|Inspect the template output and upstream content length. Verify a subsequent request has a visible document.
too-large|l|Large landing page|The server declares more than 2 MiB for the HTML document itself.|Inspect inline data and duplicated markup. Move large static assets out of the document.
bad-length|F|Invalid response length|A Content-Length value could not be read as a nonnegative decimal number.|Correct the component calculating the byte length and verify the header on an ordinary page load.
different-lengths|M|Conflicting response lengths|A response supplied inconsistent byte counts.|Compare origin and proxy framing. Let the final sender calculate one length for the transmitted representation.
short-body|M|Incomplete document|The connection ended before the declared end of a document within the capture limit.|Compare the origin file size with proxy transfer logs and check for interrupted writes.
length-on-empty|f|Length on a no-content response|A 204 response advertised a nonzero body length.|Remove the payload from the no-content handler or return the appropriate status for a document.
transfer-length|f|Two response framing methods|The response contains both Transfer-Encoding and Content-Length.|Have the final intermediary choose a single framing method and remove the obsolete length after conversion.
chunk-order|f|Chunking in the wrong position|Another transfer coding follows chunked encoding.|Correct the order of transformations so the last transfer coding provides the final framing.
chunk-repeat|f|Repeated chunking|The chunked transfer coding was listed more than once.|Ensure only one layer applies chunked framing. Check the response after it passes the last proxy.
old-transfer|f|Transfer coding on HTTP/1.0|An HTTP/1.0 response advertised transfer coding.|Align the front-end protocol with the selected framing or send a fixed-length response to older clients.
unsupported-compression|i|Unexpected compression|The server applied content encoding despite an identity-only page request.|Check compression negotiation. Confirm the proxy respects the accepted encoding and serves readable text to simple clients.
conflicting-connection|l|Connection policy conflict|Both close and keep-alive connection tokens are present.|Remove stale hop-specific connection directives at the proxy boundary.
partial-without-range|f|Partial response lacks range metadata|A single-part 206 has no Content-Range field.|Return the byte interval and total size for partial files or serve a full response.
range-on-full|l|Range on a complete response|Content-Range accompanies an ordinary 200 response.|Confirm the cache serves the complete object and keeps range metadata on partial responses only.
range-order|f|Reversed byte interval|The end of a declared byte range precedes its start.|Correct offset arithmetic in the file-serving or media handler and verify the first and last byte numbers.
range-size|f|Byte interval exceeds file|The declared final byte is at or beyond the total file length.|Refresh the object length used by the range handler. Check whether a replaced file retained an older size.
range-length|f|Byte count disagrees with interval|A single byte range and the reported content length describe different sizes.|Check inclusive byte boundaries and update the length after any proxy conversion.
missing-allow|l|Allowed methods omitted|HTTP 405 provided no Allow header.|Have the method handler return its supported method list so clients can distinguish the route from a missing resource.
invalid-retry|F|Unreadable retry instruction|Retry-After is neither a delay in seconds nor a readable HTTP date.|Use a whole number of seconds or an HTTP date and verify that clients can calculate a retry window.
expired-retry|i|Retry deadline already passed|Retry-After points to a time earlier than the response Date.|Check time synchronization and the code calculating the retry deadline.
retry-schedule|F|Monitor interval shorter than requested pause|A throttled or unavailable endpoint requested a longer delay than the recurring check interval.|Respect the retry window. Pause unnecessary checks and review the configured schedule with the owner.
missing-challenge|f|Sign-in method not advertised|HTTP 401 arrived without a WWW-Authenticate challenge.|Review the sign-in middleware and proxy header forwarding so authorized clients can initiate the expected flow.
bad-date|l|Unreadable server time|The response Date could not be interpreted as an HTTP date.|Correct the date formatter and check that only a single HTTP date is emitted.
clock-skew|F|Response clock differs from the monitor|The response date plus reported cache age differs from the monitor by over ten minutes.|Compare clocks on the monitor, origin and caching layer. Verify time synchronization before diagnosing expiry errors.
duplicate-date|l|Multiple response clocks|The response contains different Date header values.|Choose one authoritative response timestamp. Stop the last proxy from appending a competing date.
modified-future|f|Modification time ahead of response|Last-Modified is more than one minute later than the response Date.|Check file timestamps and application clock settings before relying on conditional requests.
bad-modified|l|Unreadable modification date|Last-Modified could not be parsed as a timestamp.|Supply the file modification time using HTTP date formatting or omit the validator when unknown.
stale-warning|i|Legacy warning present|An intermediary supplied a legacy stale-response warning.|Review cache refresh errors and compare the stored copy with the current origin version.
""",
    "https://www.rfc-editor.org/rfc/rfc9110.html",
)


group(
    "cache",
    "web",
    "Caching & refresh",
    "A new response with cache metadata",
    """
age-invalid|f|Malformed cache age|Age is not a nonnegative integer.|Correct the cache age calculation and emit the number of elapsed seconds only.
age-multiple|f|Conflicting cache ages|Different cache layers reported incompatible Age values in one response.|Have the final cache recalculate and replace the previous Age field.
invalid-ttl|F|Invalid freshness lifetime|The max-age directive contains a value other than a nonnegative integer.|Use a whole number of seconds. Keep human-readable duration units out of Cache-Control.
invalid-shared|f|Invalid shared cache lifetime|The shared freshness setting s-maxage is not a whole nonnegative duration.|Correct the shared-cache expiration setting separately from browser caching.
duplicate-ttl|f|Conflicting freshness lifetimes|Two distinct max-age values appear in the same cache policy.|Consolidate application and reverse proxy expiration rules so one lifetime remains.
privacy|F|Conflicting cache audience|Cache-Control contains both private and public.|Confirm who may reuse the response and have the application emit one unambiguous audience policy.
nostore-ttl|l|Unused cache lifetime|A no-store response also asks for a positive freshness lifetime.|Keep no-store on content that must stay out of caches. Remove the redundant lifetime from that route.
stored|F|Cache age on a no-store response|A no-store response reported a positive cache age.|Verify whether policy was added after a cache hit. Review cache logs and retire obsolete copies through normal maintenance.
immutable-zero|l|Immutable content expires immediately|An immutable representation has max-age set to zero.|Use a versioned URL with a useful lifetime or drop the immutable hint on frequently changing resources.
revalidate|l|Conflicting stale reuse options|A response requires revalidation and also requests stale-while-revalidate.|Decide whether stale content is acceptable and align the cache behavior with the chosen freshness requirement.
stale-window|l|Invalid background refresh duration|The stale-while-revalidate extension has an invalid duration.|Set a whole-second refresh window based on the time needed to regenerate the resource.
error-window|l|Invalid error fallback duration|The stale-if-error extension has an invalid duration.|Set an explicit error fallback window in seconds and verify the cache can serve an approved last good copy.
stale|i|Response older than its lifetime|Age exceeds max-age without an explicit stale reuse window or shared override.|Review cache hit and revalidation logs. Confirm whether an origin outage prevented a refresh.
very-long|l|Long-lived HTML navigation|An HTML document advertises more than a week of freshness.|Check how deployments invalidate the landing page. Reserve long lifetimes for versioned assets where practical.
expires|l|Unreadable expiry date|Expires is not a usable HTTP date or a conventional immediate expiry value.|Correct the Expires date or use an explicit Cache-Control policy.
etag|l|Unquoted entity tag|A response validator does not follow the quoted entity-tag format.|Let the framework generate a quoted validator and verify conditional refresh behavior.
etag-duplicate|f|Competing entity tags|The same response provides multiple different entity tags.|Choose which layer owns versioning and remove validators for superseded representations.
vary-all|n|Universal cache variation|The Vary field contains a wildcard.|Review whether a more specific request dimension can safely describe the representation.
vary-repeat|l|Repeated variation dimension|The cache key lists a request header more than once.|Deduplicate Vary entries where the application and reverse proxy combine their lists.
encoding-key|l|Compressed variants share a cache key|A cacheable encoded response omits Accept-Encoding from Vary.|Confirm the cache distinguishes encoded and identity variants, then declare the correct variation dimension.
language-key|l|Localized variants share a cache key|A publicly cacheable localized response advertises language negotiation but omits Accept-Language from Vary.|Verify that the locale comes from the URL or include the language request header in the cache key.
revalidation-cost|l|Revalidation without validators|A no-cache 200 response has neither an entity tag nor a modification date.|For stable content, provide an accurate validator so returning clients can refresh without transferring the entire document.
""",
    "https://www.rfc-editor.org/rfc/rfc9111.html",
)


group(
    "page",
    "web",
    "Page usability",
    "A complete HTML document in the existing page sample",
    """
no-title|l|Missing document title|The static document has no title element.|Give the page a descriptive title so operators can recognize the browser tab and the directory entry.
blank-title|l|Empty page title|A title element is present but contains no text.|Check the page title template and provide a meaningful fallback before scripts initialize.
titles|l|Multiple page titles|The document supplied more than one title outside embedded graphics.|Move title ownership to one layout component to keep the browser tab consistent.
language|l|Language unspecified|The root element has no declared document language.|Set the primary language on the HTML element for speech and translation tools.
viewport|l|No mobile viewport hint|The document omits a mobile viewport declaration.|Add a device-width viewport and test the dashboard on a narrow phone before deployment.
zoom|f|Page restricts zoom|The viewport explicitly disables user scaling or caps zoom at one.|Allow pinch zoom and verify controls still work with enlarged text.
viewports|l|Multiple viewport policies|The page declares more than one viewport policy.|Combine responsive layout settings into one viewport declaration.
refresh|f|Rapid automatic reload|A page refresh directive reloads the same document in under 30 seconds.|Replace full-page refreshes with targeted updates where possible. Preserve scroll position and keyboard focus.
meta-redirect|n|Delayed page forwarding|A timed HTML refresh sends visitors to another page.|Check the final landing experience. Prefer a direct server redirect when the destination is stable.
ids|f|Repeated element identifiers|The initial document repeats a nonempty element ID.|Assign distinct IDs and update associated labels, links and script selectors.
labels|f|Label points to a missing control|A form label names an ID absent from the initial document.|Match the label target to its control and check that activating the label moves focus correctly.
names|f|Form controls without labels|A visible input, select or text area lacks a native label or an accessible name in the markup.|Provide persistent field labels and verify their accessible names after the application loads.
password|l|Password field missing completion intent|A password control omits an autocomplete purpose.|Specify the appropriate current or new password purpose so password managers can distinguish the fields.
image-alt|l|Images lack text alternatives|An image omits its alt attribute and has no explicit decorative role.|Describe informative images. For purely decorative images, provide an empty text alternative.
image-button|f|Image submit control lacks a name|An image submit button has no alternative text or accessible label.|Name the action performed by the image button and verify it with keyboard navigation.
iframe|l|Untitled embedded document|A frame has no title or accessible label.|Give each embedded view a concise purpose so users can distinguish frames.
button|f|Unlabeled button|A button in the markup has no text, image alternative or accessible label.|Give icon-only buttons an accessible name describing their action.
empty-link|l|Unnamed navigation link|An interactive link has no text or accessible alternative in the initial markup.|Add a descriptive link name, including for icon and image navigation.
broken-fragment|l|Missing local navigation target|A simple in-page fragment points to no ID or named anchor in the document.|Check section links after rendering. Repair outdated anchors while retaining useful bookmarks.
heading-skip|l|Heading levels jump|An adjacent heading pair descends by more than one level.|Reorder headings to reflect the outline and use styling for visual size.
empty-heading|l|Empty heading|A heading element contains no text or accessible alternative.|Populate the heading or remove it if the section has no content.
main|l|Several visible main regions|Multiple main landmarks are present without hidden attributes.|Use one primary main landmark for the current view and hide inactive views appropriately.
positive-tab|l|Manual keyboard order|An element has a positive tabindex value.|Arrange interactive controls in a logical document order and verify forward and reverse tab movement.
dialog|f|Dialog lacks a name|A dialog has no accessible naming attribute.|Associate its visible heading with the dialog and verify focus enters the correct window.
aria-label-ref|f|Missing accessible name source|An aria-labelledby reference has no matching ID in the initial markup.|Repair the element reference and inspect the resulting accessible name after loading.
aria-description-ref|l|Missing field instructions|An aria-describedby reference has no matching element in the markup.|Reconnect the field to its help or validation message and confirm that assistive tools announce it.
aria-control-ref|l|Missing controlled region|An aria-controls reference names an absent region.|Check the expanded state in the live page and update the control reference if the panel was renamed.
table|l|Data grid lacks header cells|A nonpresentational table has several rows with data cells and no headers.|Add column or row headers for data. Mark layout-only tables as presentational where appropriate.
nested-action|f|Nested interactive controls|An anchor contains a button or a button contains an interactive anchor.|Separate the actions and verify each one has an independent focus target.
media|l|Video has no caption track|A video with controls lacks a captions track in the static document.|Check that spoken media has synchronized captions, including any tracks added by the player.
autoplay|f|Automatic audio playback|An audio or video element requests autoplay without initial muting.|Use explicit playback controls or start the media muted and let the visitor enable sound.
base|l|Several document base URLs|More than one base element sets the document URL.|Keep one base address and verify relative stylesheet and navigation paths.
charset|l|Competing page encodings|The page contains different character encoding declarations.|Use a single encoding declaration and save the template with the same character set.
empty-source|f|Asset without a source|An image or external script has an explicitly empty source value.|Check missing template variables and omit optional resources until a valid path exists.
dupe-script|l|Repeated external script|The same script URL appears in multiple identical script loading modes.|Inspect duplicate bundle imports and make sure initialization handlers run only once.
canonical|l|Contradictory canonical URLs|The document declares multiple distinct canonical destinations.|Keep one canonical link for the page and check the deployment base URL.
""",
    "https://www.w3.org/WAI/WCAG22/quickref/",
)


group(
    "cert",
    "web",
    "Certificate dates",
    "A certificate observed during an existing HTTPS connection",
    """
expired|H|Certificate expired|The monitor clock is past the observed certificate end date.|Renew the certificate, install it on the listener serving this page and confirm the new expiry date after another check.
future|H|Certificate not yet valid|The observed validity window begins in the future.|Compare host and issuer clocks. Confirm the intended certificate was deployed at the correct activation time.
soon|M|Certificate renewal due|The current certificate expires within 30 days and has used at least two thirds of its lifetime.|Check the renewal schedule and deployment job. Confirm the replacement is actually served before the old certificate expires.
unchanged|F|Expired certificate still served|An expired certificate end date has persisted across at least two observations more than a day apart.|Compare the configured certificate with the active listener, including the reverse proxy. Verify that the deployment reloaded the renewed file.
shorter|i|Replacement expires earlier|A new validity window ends more than seven days before the previous one.|Compare the intended certificate rollout with the served expiry. Check for a rollback or a different front end.
rotation|n|Certificate renewed|The observed certificate validity start and end both moved forward.|Confirm the new date matches the renewal record and update the next maintenance reminder.
""",
    "https://www.rfc-editor.org/rfc/rfc5280.html#section-4.1.2.5",
)


group(
    "redirect",
    "web",
    "Redirects",
    "A recorded redirect or verified landing page",
    """
unverified|F|Unverified redirect|The server redirected the request but no destination was verified and no more specific reason was recorded.|Open the original page in a browser and compare the expected destination with the configured landing address.
empty|F|Redirect without a destination|The redirect did not contain a usable Location value.|Check the redirect rule and the proxy forwarding policy. Verify that a destination is returned for the original page.
external|i|Redirect to a different host|Navigation would leave the original IP or switch to a hostname.|Verify the intended hostname using the site configuration. Maintain the host boundary and open the trusted address directly when needed.
parameters|n|Redirect needs request parameters|Navigation stopped at a destination containing a query string.|Confirm the application offers a stable entry URL. Keep temporary sign-in parameters out of saved addresses.
downgrade|M|HTTPS destination switches to HTTP|A redirect from HTTPS proposed an HTTP destination.|Check the public base URL and trusted proxy scheme settings. Verify navigation remains on HTTPS throughout.
scheme|f|Unsupported navigation scheme|The destination uses a scheme other than HTTP or HTTPS.|Provide a standard web landing page for browsers and launch specialized clients from that page.
restricted|n|Destination outside preview policy|The destination did not pass the existing path, port or exclusion policy.|Check the allowed application landing route and leave exclusions for sensitive actions in place.
cycle|M|Redirect loop|Navigation returned to a previously visited address.|Compare canonical hostname, scheme and trailing slash rules across the proxy and application. Keep one redirect owner.
limit|F|Too many redirects|Five consecutive navigation steps did not reach a final document.|Collapse intermediate forwarding rules and update the configured application base address.
timeout|F|Forwarding timed out|A destination failed to respond within the redirect time budget.|Review the forwarding service timings and remove unnecessary redirects from the critical path.
error|F|Forwarding failed|The redirect path failed before a valid HTTP destination was returned.|Check the destination listener, certificate deployment and proxy mapping with the application owner.
landing-error|M|Destination returned an error|A followed redirect reached a 4xx or 5xx response other than a recognized sign-in challenge.|Inspect the failing landing route and map it to an active document. Check its response status after the change.
long|l|Long redirect chain|At least three hops were needed to reach a verified page.|Point the initial redirect at the canonical page and compare load times after the change.
shared|l|Duplicate landing page|Two monitored addresses on one IP point at the same verified final URL.|Check whether both entry points are intentional. Keep a preferred favorite and label any required aliases.
temporary|n|Persistent temporary redirect|The same starting endpoint has returned a temporary redirect on at least six consecutive checks.|Check whether the move has become permanent. Update the application redirect policy only after confirming the destination.
""",
    "https://www.rfc-editor.org/rfc/rfc9110.html#section-15.4",
)


group(
    "capture",
    "web",
    "Screenshots",
    "Saved attempts for the current URL with previews enabled",
    """
blocked|n|Preview left permitted scope|Chromium tried to navigate outside the permitted preview boundary.|Open the original page directly. Check whether the application can use a stable same-origin sign-in route.
loop|F|Browser navigation loop|Chromium revisited a page while following interactive navigation.|Compare script-driven navigation with server redirects and remove competing login redirects.
api|i|Preview depends on live data|The screenshot stayed blank and requested application data blocked in preview mode.|Provide a lightweight initial view or use the live dashboard for interactive data. Keep the capture browser isolated.
empty|f|Blank rendered document|The browser produced a blank image or never displayed content.|Check the browser console for missing resources, delayed rendering and startup errors. Verify a later capture after the page loads normally.
certificate|M|Preview certificate rejected|The last capture could not verify the certificate.|Check the issuing chain, expiry and identity used by the endpoint. Install the correct certificate and refresh the preview.
auth|n|Preview requires browser credentials|The capture reported a browser authentication challenge.|Use the signed-in application directly. Automatic previews cannot use a personal browser session.
runtime|F|Screenshot helper lacks navigation support|The capture requested a newer browser helper for redirects.|Review the browser image requirement under Updates and deploy the matching helper.
document|i|Preview received no HTML|The capture destination failed to supply the expected document.|Verify whether this endpoint serves a file or an API response. Use an HTML dashboard as the visual entry point.
load|i|Browser failed to finish|The last capture ended with a browser loading error.|Check the browser service logs at the capture time and verify its memory and runtime health.
stale|l|Preview refresh overdue|The cached image is older than twice its refresh interval despite a later successful website check.|Check the capture queue and available browser service. Refresh this image if the old view is misleading.
previous|n|Old screenshot retained|A newer capture attempt failed while an older image remained available.|Use the image timestamp when reviewing the site. Verify current changes directly before relying on the cached view.
old-url|l|Stored image belongs to an old URL|The saved screenshot address differs from the current destination.|Verify the new landing URL and refresh the screenshot to replace the obsolete view.
""",
    "https://github.com/2004lkw/FrostScope-LAN/blob/main/docs/installation.md#website-screenshots",
)


group(
    "site",
    "web",
    "Website availability",
    "A monitored website",
    """
offline|M|Website offline|The website reached the configured consecutive miss threshold.|Check the maintenance schedule and the service status on the host. Confirm the next scheduled check succeeds.
missed|n|Website missed a check|The latest check missed a previously responding website below its offline threshold.|Compare the check time with recent network changes and wait for the next result before declaring an outage.
favorite|L|Name this favorite|A responding favorite still has no custom name.|Add a custom name in Websites so the favorite stays recognizable after page title changes.
label-copy|l|Repeated custom website name|Different monitored endpoints share a custom name but lead to different URLs.|Add the site or function to each label to distinguish the intended destinations.
placeholder|l|Generic landing title|The site still reports a default placeholder title without a custom name.|Identify the intended application. Give it a specific title or add a custom label in Websites.
same-title|l|Ambiguous site titles|Unlabeled pages on at least three IPs share an identical title.|Add function and location to the custom names of visually identical dashboards.
untitled|l|Unidentified website|A responsive HTML page has neither a usable detected title nor a custom label.|Add a short identifying name and confirm it opens the expected interface.
bad-text|l|Unreadable title characters|A website title contains Unicode replacement characters.|Check the page encoding declaration against the actual file encoding and correct the template.
stale|F|Scheduled website overdue|The last check predates three scheduled intervals and is at least a day old.|Review the run history for skipped jobs and exclusions. Confirm this address still belongs to the intended scope.
never-back|i|One sighting followed by losses|A website has one success followed by at least four misses.|Compare the first sighting with temporary equipment or a deployment test. Confirm ownership before retaining it.
partial|f|One web endpoint missing|One monitored site is offline while a sibling on the same host has a newer positive response.|Check the individual application process and its route before treating this as a host outage.
ping-alive|i|Host answered during a web outage|A ping replied within five minutes of a failed website check.|Review the website listener and application logs separately from the device network connection.
service-alive|i|Other service still available|Another monitored service responded near the failed website check.|Identify which application owns the unavailable route and compare its startup or maintenance window.
title-drift|l|Landing title changed|A website title change was recorded in the past day.|Compare the new title with the intended application before changing labels or bookmarks.
url-drift|i|Entry address changed|The website entry URL changed during the past day.|Check whether the expected HTTP or HTTPS address changed and update managed bookmarks if appropriate.
destination-drift|i|Landing destination changed|The recorded destination changed in the past day.|Review the new route in website details and confirm it belongs to the intended deployment.
status-drift|n|Response status changed|A change to the original HTTP response status was logged in the past day.|Compare the original status with the final page and record expected application changes.
redirect-churn|F|Unstable landing address|At least three destination changes were logged in a day.|Check for multiple application instances advertising different base paths or conflicting proxy rewrites.
""",
    "",
)


group(
    "history",
    "web",
    "Reliability & performance",
    "Recent checks of the same website in completed runs",
    """
recovered|n|Website recovered|A successful response follows a confirmed offline result.|Review recovery time against maintenance records and confirm the service remains available.
flapping|M|Website alternating up and down|At least four transitions between replies and misses occurred in eight checks.|Compare transition times with health checks, sleep timers and application restarts. Correlate with another device on the same network.
availability|F|Low response rate|Fewer than 80 percent of the last ten checks returned an HTTP response.|Check the failed time slots against backups and planned restarts. Investigate persistent gaps with the service owner.
recurring|M|Recurring website outages|Three distinct offline episodes occurred within the latest twenty completed checks.|Compare the start of each outage with scheduled maintenance or periodic resource pressure.
server-burst|M|Repeated server failures|At least three of five consecutive HTTP results were server errors.|Group application log entries for these requests by dependency and review the first failure.
throttle|F|Recurring rate limits|At least two of the last six responses asked the monitor to slow down.|Coordinate all monitoring clients with the service quota and schedule lower-frequency checks.
auth-change|i|New access challenge|A 401 or 403 replaced three consecutive successful page responses.|Confirm the intended sign-in rollout with the application owner and document the new access expectations.
auth-cleared|i|Sign-in response changed to success|A 2xx response replaced three consecutive 401 or 403 responses.|Verify that the page is the intended public landing or sign-in screen. A status alone cannot confirm access to protected data.
redirect-return|i|Redirect replaced a working document|An unresolved redirect followed three completed 2xx checks.|Check the recent base path or hostname change and update the documented entry point.
route-lost|F|Previously available route missing|HTTP 404 or 410 replaced a run of at least three successful page results.|Review the release route table and restore a stable landing path or retire the old bookmark.
mixed-results|i|Inconsistent HTTP results|Four distinct final HTTP status codes occurred in the last eight replies.|Compare the response sequence with load balancer membership and rollout times.
error-recovered|n|Server error cleared|A successful document follows two server errors.|Confirm the fix on subsequent checks and record the recovery in the incident notes.
slow|f|Repeated slow page loads|The last three successful checks each took at least two seconds.|Compare browser timing with the monitor and profile the application route and upstream latency.
regression|F|Page latency regressed|The last three median response times are at least triple the previous seven baseline and 500 ms higher.|Compare the latest deployment or proxy change with the earlier timing baseline. Verify improvement after corrective work.
spike|i|Isolated response delay|One response exceeded five times the previous five check median and took over one second.|Compare that timestamp with a backup job, resource spike or network interruption before tuning timeouts.
jitter|f|Wide response time spread|The last ten successful responses span at least two seconds with at least three slow samples.|Compare timing by backend and check queue depth on the slower instances.
trend|f|Progressive page slowdown|Five consecutive response times climbed by a combined total of at least one second.|Check for a growing request queue, exhausted connection pool or accumulating background work.
redirect-cost|l|Slow forwarding path|Three slow successful checks ended at a verified redirect destination.|Compare direct and redirected page timing in browser tools. Remove obsolete intermediate routing.
sample-gap|l|Gaps in periodic results|Successive scheduled observations of this site were separated by more than four normal intervals.|Review schedule changes, maintenance and host availability during the gap before interpreting trend data.
login-loop|i|Alternating sign-in state|The last six responses alternate between sign-in challenges and successful status codes.|Compare authentication middleware across application instances and confirm all backends agree on the entry page.
""",
    "",
)


group(
    "service",
    "service",
    "Service reliability",
    "Services enabled and matching saved results",
    """
closed|M|Previously open port is closed|The latest result is closed and this exact service previously responded.|Check planned downtime or a port change. Review the service status on the host and confirm the expected port with its owner.
unknown|i|Previously seen service is uncertain|An unanswered or inconclusive check followed a known positive service result.|Check maintenance and connectivity before declaring downtime. Keep unknown results distinct from confirmed closures.
snmp-lost|F|SNMP reporting interrupted|Three consecutive SNMP checks were unanswered after a previous reply.|Review the device monitoring configuration and expected management network. An unanswered check does not establish device failure.
never|l|No recorded response for a selected service|At least ten completed observations of this service have never produced a reply on this device.|Confirm the service is expected on this device and correct the configured service name or port if necessary.
flapping|M|Service repeatedly opens and closes|At least four transitions between confirmed open and closed occurred in eight consecutive TCP observations.|Compare process restart and watchdog logs with the changes in service availability.
recovered|n|Service listening again|An open result followed an explicitly closed result.|Check that the owning application has returned to normal operation and document the maintenance end.
unknown-run|f|Repeated inconclusive TCP results|Five consecutive TCP observations were unknown after a previous successful check.|Check network availability and local service logs before interpreting the results. Review the monitor timeout if the connection is slow.
new|n|First service confirmation|The latest positive reply followed a history of at least three previously negative checks and no earlier response in that window.|Confirm the new service was expected and document its owner and maintenance schedule.
old|i|Long-unconfirmed service|A monitored service has gone at least 30 days without a new positive response and has recent checks.|Review the device inventory and confirm whether the old assignment was retired.
web-live|i|Device website still working|A website on the same host answered within five minutes of this confirmed service closure.|Check the individual service configuration and confirm its process is running.
ping-live|i|Ping reply during service closure|The device answered a ping within five minutes of this confirmed closure.|Verify the service startup setting and expected listener on the responding device.
partial|f|One service down among peers|A closed service shares a host with a different service that just responded.|Compare service-specific dependencies and update records if one service moved.
port-move|i|Service recorded on a different port|A current service reply shares its name and IP with a previously seen unmonitored port.|Confirm the new port assignment and update application documentation and saved integrations.
reassigned|i|Service label changed on this port|A currently responding service uses a port previously recorded under a different, now unmonitored service name.|Review the old and new labels against the service inventory. Update any notes tied to the previous assignment.
web-alias|i|Web and service labels overlap|A responsive web endpoint shares a TCP port with a differently labeled service check.|Check the application configuration before attributing either protocol to that listener.
unverified-web|l|Web service label lacks a page|An enabled HTTP service check reported an open port but its monitored website is offline.|Check the configured website address and application logs. A TCP connection alone cannot validate a page.
intermittent|f|Sporadic service visibility|A service responded in only one or two of ten recent checks and is currently responding.|Compare service operating hours and device sleep behavior with the recurring checks.
degraded|f|Service reliability fell|At least four of the previous five checks replied but at most one of the latest five did.|Review the point where reliability changed and correlate it with configuration changes on the device.
simultaneous|i|Several services closed together|Two previously responding services on the same host reported closure within one minute.|Review device-wide maintenance and common dependencies before investigating separate application failures.
cluster|i|Same service closed on several hosts|At least three hosts reported confirmed closure of the same previously responding service within five minutes.|Compare coordinated service updates and shared maintenance schedules across the affected hosts.
""",
    "",
)


group(
    "dns",
    "dns",
    "DNS consistency",
    "Pi-hole Sync enabled and the record present in a successful comparison",
    """
missing|M|Missing DNS entry|A saved record is absent on another responding server.|Fetch a fresh comparison in Pi-hole Sync. Check which servers should share this record and review the proposed additions before committing.
multiple|I|Multiple DNS values|Online snapshots report alternate values for this record.|Compare the values and their servers in Pi-hole Sync. Verify any intended address pool with its owner before merging.
alias-address|M|Alias and address coexist|One server has both an address and an alias at this name.|Decide whether the canonical name should contain addresses or point elsewhere. Move the alias to a separate name after checking its clients.
alias-split|M|Alias targets disagree|Different online servers use distinct canonical targets for this alias.|Confirm the expected destination per location. Document any intentional split view or reconcile the targets in Pi-hole Sync.
alias-many|M|Multiple alias targets on one server|A single comparison contains two distinct CNAME targets for this owner.|Choose one canonical target for the alias and publish any intended address pool at the destination.
ttl|F|Different alias lifetimes|The same alias and destination have different explicit TTL values.|Compare the intended propagation delay across locations. Set a consistent TTL if clients need the same refresh behavior.
ttl-zero|l|Uncached alias|A CNAME has an explicit zero second lifetime.|Check the need for immediate changes. If the alias is stable, choose a short positive lifetime and watch resolver load.
ttl-long|l|Slow alias refresh|An explicit alias TTL exceeds one week.|Allow time for old answers to expire before a move. Shorten the lifetime in advance of the next cutover.
self|H|Alias points to itself|The alias target equals the record name.|Replace the self-reference with the intended canonical host. Confirm the saved chain terminates at an address.
loop|H|Circular alias chain|Following at least two aliases on the same server returns to a visited name.|Trace the chain on the affected server. Repoint the closing alias to the final host and refresh the comparison.
chain|f|Long alias chain|Four or more distinct aliases occur on a single resolution path.|Check whether intermediate aliases still carry a purpose. Link stable aliases directly to the final host.
external|n|Alias target outside the snapshot|A direct alias target has no local A, AAAA or CNAME entry on a source server.|Check the upstream zone for the target. An externally managed answer may be intentional.
literal|M|Alias aimed at an IP literal|A CNAME destination parses as an IP address.|Create the address on a canonical host and point the alias to its name. Verify the intended record family.
divergent|F|Alias resolves differently by server|The same alias chain ends at different local address sets on responding servers.|Compare terminal address records, including intermediate aliases. Document location-specific routing if it is intended.
local|l|Multicast name overlap|A unicast DNS entry uses the .local suffix.|Check how clients choose between multicast and unicast resolution. Plan a controlled rename for inconsistent clients.
short|l|Single-label DNS name|The saved host has no domain component.|Check client search suffixes. Publish a fully qualified companion name for clients on other networks.
numeric|l|IP-like record name|A DNS name itself parses as an IPv4 address.|Use a descriptive hostname to avoid ambiguity between a literal address and a lookup.
underscore|l|Underscore in a host label|An address record contains an underscore in its host name.|Check client compatibility. Provide a conventional host alias if any application rejects the name.
short-target|l|Single-label alias target|An alias with a qualified owner points to a single-label destination.|Confirm how the target is expanded in the zone. Use a fully qualified destination for predictable resolution.
hyphen|l|Host label boundary|A host label starts or ends with a hyphen.|Check hostname compatibility for the affected clients. Move the hyphen inside the label and adjust dependent records.
alias-depth|f|Alias traversal budget reached|The current local path still has another alias after 64 distinct steps.|Inspect the local zone and point the high-level alias directly at its intended terminal host.
stale|f|Old DNS sighting|A tracked unambiguous address was last seen over 30 days ago.|Review lease history and the owner of the entry. Check for infrequently powered devices before considering a deletion.
unseen|l|No positive sighting for this address|A tracked unambiguous address has no saved positive observation.|Compare the address with your lease inventory and monitoring coverage. An absent sighting alone does not establish disuse.
scope|n|Unmonitored DNS address|A direct IPv4 value falls outside the configured ranges.|Check whether this entry belongs to a different location and document its monitoring owner.
ptr|l|Forward and reverse names differ|A resolved reverse name differs from a unique, directly recorded IPv4 name.|Compare the intended canonical host with its reverse mapping. Retain intentional aliases.
fanout|l|Many names share one address|At least eight distinct local names have the same direct IPv4 value.|Identify any shared proxy and record its owner. Review the affected names together before moving the address.
""",
    "https://www.rfc-editor.org/rfc/rfc1034#section-3.6.2",
)


group(
    "address",
    "dns",
    "DNS destinations",
    "A direct address in a successful Pi-hole comparison",
    """
unspecified|i|Unspecified destination|A record points to an all-zero IPv4 or IPv6 address.|Check whether this name is intentionally blocked. Replace an unintended placeholder with the assigned address.
loopback|i|Loopback destination|A host other than localhost directs clients to a loopback address.|Check whether the application is expected to run on each client. Publish a reachable address if the host is shared.
multicast|i|Group destination|An address record uses a multicast destination.|Verify the consumers expect a group address. Use a distinct unicast name for ordinary host access.
link|i|Link-scoped destination|A direct record uses a link-local address.|Check whether all clients share that link. Assign a stable routed address if other segments need the service.
broadcast|i|Limited broadcast destination|An A record uses the all-ones IPv4 address.|Confirm the name is reserved for broadcast use. Correct any accidental subnet or host placeholders.
example|l|Documentation destination|The address belongs to an IPv4 or IPv6 documentation prefix.|Check for an example copied from a template. Substitute the assigned value for a production host.
mapped|l|Mapped IPv4 in IPv6 entry|An AAAA record contains an IPv4-mapped address.|Publish the actual IPv4 address as A. Add a native IPv6 value when one is assigned.
benchmark|l|Benchmark network destination|An A record uses the IPv4 benchmarking range.|Check whether this record belongs to a performance lab or virtual network before using it as a shared host.
localhost|M|Localhost points away from this client|A localhost address record has a non-loopback destination.|Confirm the name was intended. Give shared applications their own name and restore the local mapping.
""",
    "https://www.iana.org/assignments/iana-ipv4-special-registry/iana-ipv4-special-registry.xhtml",
)


group(
    "device",
    "device",
    "Device identity & reachability",
    "A known in-scope IP with the relevant inventory, ping or reverse DNS evidence",
    """
favorite|l|Unnamed device favorite|A favorite IP has no custom device label or resolved hostname.|Assign a concise name in Full Network. Include the role or location to distinguish similar devices.
labels|l|Shared device label|Two or more known IPs have the same custom device label.|Confirm whether these addresses belong to one device. Add a location or interface qualifier where useful.
ptr-shared|i|Shared reverse name|A successfully resolved name currently maps back from multiple IPs.|Check whether these are interfaces on a single device. Review lease assignments before correcting reverse mappings.
ptr-lost|f|Former name no longer resolves|The last reverse lookup returned no name after a prior successful lookup.|Compare the active lease with the reverse zone and check for an expired record.
ptr-timeout|i|Cached name after resolver timeout|A previously resolved host name remains cached after a timed-out reverse lookup.|Check connectivity to the configured resolver and wait for a successful refresh before trusting the cached name.
ptr-change|i|Recent reverse name change|A saved reverse lookup for this known IP changed within the last day.|Review the DHCP lease and current hostname. Check address ownership before retaining a permanent device name.
slow|f|Long ping round trip|The last successful ping took 250 ms or longer.|Compare latency with nearby devices on the same path. Check link quality and congestion before changing timeouts.
silent-web|n|Website answers without ping|A silent ping coincides with an online website on this IP within five minutes.|Use the website response as the availability signal. Record any expected ping policy on the device.
silent-service|n|Service answers without ping|A silent ping coincides with a service reply on this IP within five minutes.|Confirm the service is the intended health signal and document the ping behavior.
lost|i|Device stopped answering ping|A formerly replying address has a silent check and no newer positive observation.|Review sleep settings and the most recent lease. Look for independent positive evidence before treating the device as offline.
dormant|f|Favorite unseen for a month|No saved positive sighting for a favorite in 30 days, despite a recent check.|Confirm the device is still in service and the address is assigned. Remove the favorite only after checking its owner.
partial|f|Several websites unavailable together|At least two monitored websites are offline at one address while a third recently replied.|Compare the affected applications for a shared proxy or maintenance window. Verify each service after recovery.
import|l|Imported identity never confirmed|An imported device has no local positive observations after a completed ping check.|Compare the inventory source and the active lease. Keep sleeping or intentionally isolated devices documented.
new|n|First local sighting|The first local observation of this device was in the past day.|Identify its owner from inventory and add a short role label. Confirm it belongs in this workspace.
""",
    "",
)


group(
    "wifi",
    "device",
    "UniFi clients & radio",
    "UniFi enabled with fresh positive controller observations",
    """
weak|F|Very weak Wi-Fi signal|A live wireless client reports less than −80 dBm.|Check signal near the client and its current access point. Compare another reading after moving obstructions or repositioning the client.
marginal|l|Marginal radio signal|A live client reports between −80 and −71 dBm inclusive.|Compare roaming and throughput in the affected area. Review placement if calls or transfers are interrupted.
latency|f|Weak radio with high latency|A client below −70 dBm replied to ping in at least 150 ms near the same time.|Compare latency near the access point. If it improves, inspect local interference and coverage.
strong-delay|f|Slow replies despite a strong signal|A wireless client at −60 dBm or better has a concurrent ping of at least 250 ms.|Review access point load, uplink congestion and client power saving. Compare wired latency to the same location.
missing-band|l|Wireless band missing|A live wireless client has a signal reading but no reported radio band.|Check whether the controller reports the current station band and confirm the integration can read station details.
missing-signal|l|Wireless strength missing|A live client has a radio band but no usable signal in dBm.|Check controller telemetry for the station. Leave signal unknown when the controller only provides relative quality.
macs|M|Different hardware addresses at one IP|Two distinct MAC addresses are reported live for one IP.|Compare controller sites and current leases for address reuse or overlapping locations before attributing activity.
ips|i|One MAC at multiple IPs|A single normalized live MAC appears at different in-scope addresses.|Compare address history and network interfaces. Retire stale reservations only after confirming which leases are active.
dual|i|Connection type disagreement|Live observations report both wired and wireless for one MAC at this IP.|Check for a recent dock or bridge change. Compare the next controller refresh with the active client path.
bands|i|Simultaneous band reports|Multiple live observations report different Wi-Fi bands for the same MAC and address.|Check for multi-link operation or a roam between observations before assigning a fixed band.
controllers|i|Multiple locations report this IP|More than one controller lists the same IP as live.|Compare site boundaries. Document shared views or overlapping locations before combining inventories.
names|l|Controller labels disagree|Two live observations use different nonempty display names for one MAC and IP.|Choose the current name from the authoritative inventory. Set a consistent custom label in Full Network.
dns|l|Controller DNS differs from reverse name|Fresh controller names for this IP omit the current reverse hostname.|Compare aliases and canonical names in the controlling zone. Retain intentional differences.
local|n|Locally assigned client address|A live client reports a locally administered unicast MAC.|Use stable inventory information for naming. Confirm device privacy settings before relying on vendor identification.
firmware|l|Mixed firmware on the same model|Live infrastructure of one model reports multiple firmware versions.|Check rollout groups and hardware revisions in the controller. Compare release notes before scheduling maintenance.
churn|f|Frequent controller identity changes|Three or more changes for this IP were recorded over the past day and a client is still live.|Review address reuse, roaming and renames against lease history. Avoid assigning one owner to a frequently reassigned IP.
""",
    "",
)


group(
    "ops",
    "system",
    "Workspace health",
    "Relevant saved scan, add-on or application records",
    """
failed|H|Scan failed|The most recently ended run failed.|Open scanner logs for the failed run. Correct the reported cause and verify a completed run before relying on the map.
interrupted|M|Scan interrupted by a restart|The last ended run was marked interrupted at startup.|Compare the restart with deployment and container events. Schedule maintenance outside the normal scan window.
cancelled|l|Repeated cancellations|The last three ended runs were all cancelled.|Review the selected scope and frequency. Set a time window long enough for a full result.
failure-rate|F|Unreliable scan completion|Three of the last ten ended runs failed or were interrupted.|Compare the affected runs and application log timestamps. Resolve recurring resource pressure or restarts.
overrun|F|Schedule shorter than run time|The last three completed scheduled runs each took longer than the configured interval.|Set a longer repeat interval using recent completion times and allow room for normal variation.
missed|f|Schedule gap|Scheduled scans are enabled and the last full or scheduled run ended more than three periods ago with no run active.|Check the schedule, time zone and application uptime. Review the next run shown in the dashboard.
duration|f|Scan time regression|A comparable complete run took at least twice the median of five previous runs and at least one minute longer.|Review the timing of ping, website and service stages. Compare timeout rates before tuning the schedule.
incomplete|M|Incomplete run counters|A completed run reports fewer completed checks than its planned total.|Review exclusions changed during the run and scanner logs. Confirm the next run accounts for all planned work.
empty|M|All previous web replies disappeared|A completed scan returned no web replies after three comparable runs with at least five each.|Verify the scanner location and any recent routing changes. Compare other health signals before treating this as many separate outages.
drop|f|Large drop in website responses|Web responses fell below half a baseline of at least ten across five comparable runs, with some replies remaining.|Compare missing hosts by subnet in Network map. Check for a common maintenance window or routing change.
new|i|Unusual growth in website count|A completed run added ten or more websites and at least a quarter of all its replies were new.|Review newly discovered entries and label groups from the same deployment. Check for scope changes.
ping|M|Ping unavailable in the scanner|Every ping check in the latest completed full run reported a local execution error.|Check the ping status in Settings and the container configuration. Verify a usable ping check before interpreting silent cells.
ping-partial|F|Partial ping execution errors|Some ping checks failed locally while other checks ran.|Check scanner logs for resource or interface errors and compare the failing time window with container events.
ping-drop|f|Ping replies disappeared|The last full check had no replies or local ping errors after three comparable runs with ten or more replies each.|Compare the ping policy and route from the scanner. Verify independent website or service results.
services|f|All service replies disappeared|A completed run checked services and returned none after three equivalent runs with at least five replies each.|Check the enabled service table and known device counts. Compare maintenance and service logs for common causes.
snapshot|f|Missing network history frame|The last completed full scan ended within a day and has no saved network history frame.|Review application logs and available space on the data volume. Check that a later completed scan appears in history.
update|M|Update check failed|The last saved release check or installation recorded an error.|Open Settings and review the update message. Check system time, outbound name resolution and release connectivity before retrying.
image|F|Dashboard image update required|The latest known release is newer and cannot be installed by the embedded updater.|Back up the data volume and review the image upgrade instructions for the release. Keep the existing volume mounted.
available|n|Dashboard release available|The last check found a newer compatible version.|Read the release notes and schedule installation while the scanner is idle. Verify the dashboard version afterwards.
controller|M|Controller refresh failed|An enabled UniFi connection recorded a failed refresh.|Review the connection status in the UniFi add-on. Check controller availability and the configured access permissions.
controller-stale|F|Controller data is stale|A previously successful enabled UniFi connection has had no refresh attempt for an hour.|Check whether background refresh is running and review application logs. Refresh the add-on and verify the timestamp.
dns-error|M|Pi-hole comparison failed|At least one configured node returned an explicit error on its last comparison.|Review the individual server status in Pi-hole Sync. Refresh all servers successfully before comparing inventory.
dns-pending|F|Unresolved DNS change|A Pi-hole change has remained pending for more than an hour.|Review the change history and compare a fresh server snapshot with the saved backup before deciding on the next step.
dns-backup|l|Old Pi-hole backup|The latest available snapshot for a configured server is more than a month old.|Fetch and download a current snapshot from Pi-hole Sync. Confirm the server and date before storing it with backups.
""",
    "",
)
