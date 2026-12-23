const $ = (id) => document.getElementById(id);

const numberFormat = new Intl.NumberFormat();

function createElement(tag, className, text) {
    const element = document.createElement(tag);

    if (className) element.className = className;
    if (text !== undefined) element.textContent = text;

    return element;
}

async function fetchJSON(url) {
    const response = await fetch(url);

    if (!response.ok) {
        throw new Error(`Request failed: ${response.status}`);
    }

    return response.json();
}

function dayKey(date) {
    return [
        date.getFullYear(),
        String(date.getMonth() + 1).padStart(2, "0"),
        String(date.getDate()).padStart(2, "0")
    ].join("-");
}

function formatPlays(plays) {
    return `${numberFormat.format(plays)} ${plays === 1 ? "play" : "plays"}`;
}

function formatDuration(ms) {
    if (!ms) return "";

    const seconds = Math.round(ms / 1000);

    return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}

function formatAgo(value) {
    const minutes = Math.floor((Date.now() - new Date(value)) / 60000);

    if (minutes < 1) return "just now";
    if (minutes < 60) return `${minutes} min ago`;
    if (minutes < 1440) return `${Math.floor(minutes / 60)} hr ago`;

    return new Date(value).toLocaleDateString("en", {
        day: "numeric",
        month: "short",
        year: "numeric"
    });
}

function createCover(url) {
    if (!url) return createElement("span", "cover");

    const image = createElement("img", "cover");
    image.src = url;
    image.alt = "";
    image.loading = "lazy";

    return image;
}

function createSpotifyLink(type, id, className, text) {
    const link = createElement("a", className, text);

    link.href = `https://open.spotify.com/${type}/${id}`;
    link.target = "_blank";
    link.rel = "noopener";

    return link;
}


// TOP LISTS

async function loadStats() {
    const data = await fetchJSON("/api/stats");

    renderShelf("top-artists", data.top_artists, item => {
        const card = createSpotifyLink("artist", item.artist_id, "card");
        card.append(createElement("strong", "", item.artist_name));
        return card;
    });

    renderShelf("top-albums", data.top_albums, item => {
        const card = createElement("div", "card");
        card.append(createElement("strong", "", item.album_name || "Unknown album"));
        return card;
    });

    renderTracks("top-tracks", data.top_tracks, track => [
        createElement("span", "track-album", track.album_name || "Unknown album"),
        createElement("span", "track-date", formatPlays(track.plays))
    ]);

    $("totals").textContent =
        `${formatPlays(data.overview.total_plays)} · ` +
        `${numberFormat.format(data.overview.unique_tracks)} different tracks`;
}

function renderShelf(elementId, items, createCard) {
    if (!items.length) {
        $(elementId).textContent = "Nothing played yet.";
        return;
    }

    $(elementId).replaceChildren(...items.map(item => {
        const card = createCard(item);

        card.prepend(createCover(item.image_url));
        card.append(createElement("small", "", formatPlays(item.plays)));

        return card;
    }));
}

function renderTracks(elementId, tracks, createColumns, emptyText = "Nothing played yet.") {
    if (!tracks.length) {
        $(elementId).textContent = emptyText;
        return;
    }

    $(elementId).replaceChildren(...tracks.map((track, index) => {
        const row = createElement("div", "track-row");
        const title = createElement("div", "track-title");
        const text = createElement("div", "track-text");

        text.append(
            createSpotifyLink("track", track.track_id, "track-name", track.track_name),
            createElement("small", "", track.artists || "Unknown artist")
        );

        title.append(createCover(track.image_url), text);

        row.append(
            createElement("span", "track-index", index + 1),
            title,
            ...createColumns(track),
            createElement("span", "track-end", formatDuration(track.duration_ms))
        );

        return row;
    }));
}


// CHARTS

// Leaves room for the value above the bar and the label below it, so tall
// bars aren't squashed to the same height.
function barHeight(ratio) {
    return `calc((100% - 48px) * ${ratio})`;
}

// Bars are { name, value, title }, and the one at highlightIndex is green
// (the newest unless told otherwise). About maxLabels names are shown, counting
// back from the newest bar, so they don't overlap.
function renderChart(elementId, bars, maxLabels, highlightIndex = bars.length - 1) {
    const maxValue = Math.max(1, ...bars.map(bar => bar.value));
    const labelStep = Math.ceil(bars.length / maxLabels);

    $(elementId).classList.toggle("chart-dense", bars.length > 31);

    $(elementId).replaceChildren(...bars.map((item, index) => {
        const column = createElement("div", "bar-column");
        const bar = createElement("div", "bar");
        const fromEnd = bars.length - 1 - index;

        column.title = item.title;
        column.classList.toggle("highlight", index === highlightIndex);
        bar.style.height = barHeight(item.value / maxValue);

        column.append(
            createElement(
                "span",
                "bar-value",
                item.value ? numberFormat.format(Math.round(item.value)) : ""
            ),
            bar,
            createElement(
                "span",
                "bar-label",
                fromEnd % labelStep === 0 ? item.name : ""
            )
        );

        return column;
    }));
}


// MINUTES PLAYED

const minutePeriods = {
    day: {
        caption: "Last 14 days",
        label: { day: "numeric", month: "short" }
    },
    week: {
        caption: "Last 12 weeks, starting Monday",
        label: { day: "numeric", month: "short" }
    },
    month: {
        caption: "Last 12 months",
        label: { month: "short" }
    },
    year: {
        caption: "Last 5 years",
        label: { year: "numeric" }
    }
};

let minutesData = null;
let minutesPeriod = "day";

async function loadMinutes() {
    minutesData = await fetchJSON("/api/minutes");
    renderMinutes();
}

function renderMinutes() {
    document.querySelectorAll(".minutes-card").forEach(card => {
        const period = card.dataset.period;

        card.setAttribute("aria-pressed", period === minutesPeriod);

        if (minutesData) {
            // The last entry is the current day, week, month or year.
            card.querySelector("strong").textContent = numberFormat.format(
                Math.round(minutesData[period].at(-1).minutes)
            );
        }
    });

    const { caption, label } = minutePeriods[minutesPeriod];
    $("minutes-caption").textContent = caption;

    if (!minutesData) return;

    renderChart("minutes-chart", minutesData[minutesPeriod].map(item => {
        const name = new Date(`${item.start}T00:00:00`)
            .toLocaleDateString("en", label);

        return {
            name,
            value: item.minutes,
            title: `${name}: ${numberFormat.format(Math.round(item.minutes))} minutes`
        };
    }), window.innerWidth < 700 ? 6 : 14);
}


// PLAYS PER DAY

async function loadActivity() {
    const days = Number($("activity-range").value);
    const data = await fetchJSON(`/api/activity?days=${days}`);

    const plays = new Map(data.activity.map(item => [item.day, item.plays]));
    const today = new Date();
    const bars = [];

    for (let i = days - 1; i >= 0; i--) {
        const date = new Date(
            today.getFullYear(),
            today.getMonth(),
            today.getDate() - i
        );

        const name = date.toLocaleDateString("en", {
            day: "numeric",
            month: "short"
        });

        const value = plays.get(dayKey(date)) || 0;

        bars.push({ name, value, title: `${name}: ${formatPlays(value)}` });
    }

    renderChart("activity-chart", bars, window.innerWidth < 700 ? 5 : 8);
}


// HOURLY LISTENING

async function loadHours() {
    const days = $("hours-range").value;
    const { minutes } = await fetchJSON(`/api/hours?days=${days}`);

    const peak = minutes.indexOf(Math.max(...minutes));
    const hourName = hour => `${String(hour % 24).padStart(2, "0")}:00`;

    $("hours-peak").textContent = minutes[peak]
        ? `You listened most between ${hourName(peak)} and ${hourName(peak + 1)}`
        : "Nothing played in this period yet.";

    renderChart("hours-chart", minutes.map((value, hour) => ({
        name: hour % 3 === 0 ? hourName(hour) : "",
        value,
        title: `${hourName(hour)}–${hourName(hour + 1)}: ` +
            `${numberFormat.format(Math.round(value))} minutes`
    })), 24, minutes[peak] ? peak : -1);
}


// YEAR IN SOUND

// Draws the year as a sound wave with one bar per day.
async function loadYear() {
    const yearSelect = $("calendar-year");
    const currentYear = new Date().getFullYear();

    // Populate the year selector once.
    if (!yearSelect.options.length) {
        for (let year = currentYear; year >= currentYear - 5; year--) {
            yearSelect.add(new Option(year, year));
        }
    }

    const year = Number(yearSelect.value);
    const data = await fetchJSON(`/api/calendar?year=${year}`);

    const bars = [];
    const date = new Date(year, 0, 1);

    while (date.getFullYear() === year) {
        const plays = data.days[dayKey(date)] || 0;
        const column = createElement("div", plays ? "wave-day played" : "wave-day");
        const bar = createElement("i");

        bar.style.height = `${plays / Math.max(1, data.max_daily_plays) * 100}%`;

        column.title = `${date.toLocaleDateString("en", {
            day: "numeric",
            month: "long",
            year: "numeric"
        })}: ${formatPlays(plays)}`;

        column.append(bar);

        if (date.getDate() === 1) {
            column.append(createElement(
                "span",
                "",
                date.toLocaleDateString("en", { month: "short" })
            ));
        }

        bars.push(column);
        date.setDate(date.getDate() + 1);
    }

    $("year-wave").replaceChildren(...bars);
    $("year-summary").textContent =
        `${formatPlays(data.total_plays)} across ` +
        `${data.active_days} active ${data.active_days === 1 ? "day" : "days"}`;

    // On small screens the wave scrolls, so start at the latest listening day.
    const latest = bars.findLast(bar => bar.classList.contains("played"));
    const scroller = $("year-wave").parentElement;

    scroller.scrollLeft = latest
        ? latest.offsetLeft - scroller.clientWidth * 0.8
        : 0;
}


// RECENTLY PLAYED

let historyItems = [];

async function loadHistory() {
    const data = await fetchJSON("/api/history?limit=50");

    historyItems = data.history;

    renderHistory();
    renderLibrary();
    renderLastPlayed();
}

function renderHistory() {
    const query = $("search").value.trim().toLowerCase();

    const matches = historyItems.filter(item =>
        [item.track_name, item.artists, item.album_name].some(
            text => text?.toLowerCase().includes(query)
        )
    );

    renderTracks(
        "history-list",
        matches,
        track => {
            const date = createElement(
                "span",
                "track-date",
                formatAgo(track.played_at)
            );

            date.title = new Date(track.played_at).toLocaleString();

            return [
                createElement("span", "track-album", track.album_name || "Unknown album"),
                date
            ];
        },
        query ? "No recent plays match your search." : undefined
    );
}

function renderLibrary() {
    // The most recent play of each track.
    const tracks = [
        ...new Map(
            [...historyItems].reverse().map(item => [item.track_id, item])
        ).values()
    ].sort((a, b) => b.played_at.localeCompare(a.played_at)).slice(0, 20);

    $("library-list").replaceChildren(...tracks.map(track => {
        const link = createSpotifyLink("track", track.track_id, "library-item");
        const text = createElement("span", "track-text");

        text.append(
            createElement("span", "track-name", track.track_name),
            createElement("small", "", track.artists || "Unknown artist")
        );

        link.append(createCover(track.image_url), text);

        return link;
    }));
}

function renderLastPlayed() {
    const track = historyItems[0];

    if (!track) {
        $("last-played").textContent = "Nothing played yet.";
        return;
    }

    const text = createElement("div", "track-text");

    text.append(
        createSpotifyLink("track", track.track_id, "track-name", track.track_name),
        createElement("small", "", track.artists || "Unknown artist")
    );

    $("last-played").replaceChildren(createCover(track.image_url), text);
    $("last-played-time").textContent = `Last played ${formatAgo(track.played_at)}`;

    if (track.image_url) tintHeader(track.image_url);
}

// Colours the header from the cover art, favouring its vivid pixels. If the
// image can't be read, the default colour stays.
function tintHeader(url) {
    const image = new Image();

    image.crossOrigin = "anonymous";

    image.onload = () => {
        const canvas = document.createElement("canvas");
        canvas.width = canvas.height = 24;

        const context = canvas.getContext("2d");
        context.drawImage(image, 0, 0, 24, 24);

        const pixels = context.getImageData(0, 0, 24, 24).data;
        const total = [0, 0, 0];
        let weights = 0;

        for (let i = 0; i < pixels.length; i += 4) {
            const rgb = [pixels[i], pixels[i + 1], pixels[i + 2]];
            const weight = 1 + (Math.max(...rgb) - Math.min(...rgb)) ** 2 / 100;

            rgb.forEach((value, channel) => total[channel] += value * weight);
            weights += weight;
        }

        // Keep the brightest channel in a range where white text is readable.
        const color = total.map(value => value / weights);
        const scale = Math.min(130, Math.max(80, ...color)) / Math.max(1, ...color);

        $("main").style.setProperty(
            "--tint",
            `rgb(${color.map(value => Math.round(value * scale)).join(" ")})`
        );
    };

    image.src = url;
}


// REFRESH

// Each section loads on its own, so one failure can't leave the others
// stuck on "Loading...".
async function loadSection(load, elementIds) {
    try {
        await load();
    } catch (error) {
        console.error(error);

        elementIds.forEach(id => {
            $(id).textContent = "Couldn't load this. Try Refresh.";
        });
    }
}

const loadActivitySection = () => loadSection(loadActivity, ["activity-chart"]);
const loadHoursSection = () => loadSection(loadHours, ["hours-chart"]);
const loadYearSection = () => loadSection(loadYear, ["year-wave"]);

async function refreshDashboard() {
    const button = $("refresh-button");
    button.classList.add("loading");

    await Promise.all([
        loadSection(loadMinutes, ["minutes-chart"]),
        loadSection(loadStats, ["top-artists", "top-tracks", "top-albums"]),
        loadActivitySection(),
        loadHoursSection(),
        loadYearSection(),
        loadSection(loadHistory, ["history-list"])
    ]);

    button.classList.remove("loading");
}


// EVENTS

$("refresh-button").addEventListener("click", refreshDashboard);
$("activity-range").addEventListener("change", loadActivitySection);
$("hours-range").addEventListener("change", loadHoursSection);
$("calendar-year").addEventListener("change", loadYearSection);

document.querySelectorAll(".minutes-card").forEach(card => {
    card.addEventListener("click", () => {
        minutesPeriod = card.dataset.period;
        renderMinutes();
    });
});

$("search").addEventListener("input", () => {
    renderHistory();
    $("history").scrollIntoView({ block: "start" });
});

// Highlight the sidebar link for the section in view.
const navLinks = [...document.querySelectorAll(".sidebar nav a")];

$("main").addEventListener("scroll", () => {
    const main = $("main");
    const atEnd = main.scrollTop + main.clientHeight >= main.scrollHeight - 4;
    const line = main.getBoundingClientRect().top + 160;

    const current = atEnd
        ? navLinks.at(-1)
        : navLinks.findLast(link =>
            document.querySelector(link.hash).getBoundingClientRect().top <= line
        ) || navLinks[0];

    navLinks.forEach(link => link.classList.toggle("active", link === current));
}, { passive: true });


// INITIAL LOAD

const hour = new Date().getHours();

$("greeting").textContent =
    hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";

refreshDashboard();
