onmessage = ({ data }: MessageEvent<number>) => {
    setInterval(() => postMessage(null), data);
};
