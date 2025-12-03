(function(window) {
    const API_BASE = window.CAPTCHA_API_BASE || '';

    const CSS = `
        .captcha-mask{position:fixed;top:0;left:0;width:100%;height:100%;background:rgba(0,0,0,0.5);display:flex;justify-content:center;align-items:center;z-index:10000}
        .captcha-modal{background:#fff;border-radius:8px;padding:20px;box-shadow:0 4px 20px rgba(0,0,0,0.3);position:relative}
        .captcha-close{position:absolute;right:10px;top:10px;cursor:pointer;font-size:20px;color:#999;border:none;background:none}
        .captcha-close:hover{color:#333}
        .captcha-title{text-align:center;margin-bottom:15px;color:#333;font-size:16px}
        .captcha-img-box{position:relative;width:300px;height:150px}
        .captcha-bg{width:300px;height:150px;border-radius:4px;display:block}
        .captcha-slider-img{position:absolute;width:60px;height:60px;left:0;pointer-events:none}
        .captcha-track{height:40px;background:#e8e8e8;border-radius:4px;position:relative;margin-top:10px;user-select:none}
        .captcha-progress{height:100%;background:linear-gradient(90deg,#4caf50,#8bc34a);border-radius:4px;width:0}
        .captcha-btn{width:50px;height:40px;background:#fff;border:1px solid #ccc;border-radius:4px;position:absolute;top:0;left:0;cursor:grab;display:flex;align-items:center;justify-content:center;font-size:18px;box-shadow:0 2px 5px rgba(0,0,0,0.1)}
        .captcha-btn:active{cursor:grabbing}
        .captcha-msg{text-align:center;margin-top:10px;font-size:14px;min-height:20px}
        .captcha-msg.success{color:#4caf50}
        .captcha-msg.error{color:#f44336}
        .captcha-refresh{position:absolute;right:5px;top:5px;background:rgba(0,0,0,0.5);color:#fff;border:none;border-radius:4px;padding:5px 10px;cursor:pointer;font-size:12px}
    `;

    function injectCSS() {
        if (document.getElementById('captcha-sdk-style')) return;
        const style = document.createElement('style');
        style.id = 'captcha-sdk-style';
        style.textContent = CSS;
        document.head.appendChild(style);
    }

    function createModal() {
        const modal = document.createElement('div');
        modal.className = 'captcha-mask';
        modal.innerHTML = `
            <div class="captcha-modal">
                <button class="captcha-close">&times;</button>
                <div class="captcha-title">请完成安全验证</div>
                <div class="captcha-img-box">
                    <img class="captcha-bg" src="" alt="">
                    <img class="captcha-slider-img" src="" alt="">
                    <button class="captcha-refresh">刷新</button>
                </div>
                <div class="captcha-track">
                    <div class="captcha-progress"></div>
                    <div class="captcha-btn">→</div>
                </div>
                <div class="captcha-msg"></div>
            </div>
        `;
        return modal;
    }

    window.Captcha = {
        show: function(options = {}) {
            injectCSS();
            const onSuccess = options.onSuccess || function() {};
            const onClose = options.onClose || function() {};

            const modal = createModal();
            document.body.appendChild(modal);

            const bg = modal.querySelector('.captcha-bg');
            const sliderImg = modal.querySelector('.captcha-slider-img');
            const btn = modal.querySelector('.captcha-btn');
            const progress = modal.querySelector('.captcha-progress');
            const msg = modal.querySelector('.captcha-msg');
            const closeBtn = modal.querySelector('.captcha-close');
            const refreshBtn = modal.querySelector('.captcha-refresh');

            let captchaData = null;
            let isDragging = false;
            let startX = 0;
            let currentX = 0;
            let track = [];

            function close() {
                modal.remove();
                onClose();
            }

            async function loadCaptcha() {
                msg.textContent = '';
                msg.className = 'captcha-msg';
                const res = await fetch(API_BASE + '/api/captcha');
                captchaData = await res.json();
                bg.src = 'data:image/png;base64,' + captchaData.bg_image;
                sliderImg.src = 'data:image/png;base64,' + captchaData.slider_image;
                sliderImg.style.top = captchaData.y + 'px';
                sliderImg.style.left = '0px';
                btn.style.left = '0px';
                progress.style.width = '0';
                currentX = 0;
            }

            closeBtn.onclick = close;
            refreshBtn.onclick = loadCaptcha;
            modal.onclick = (e) => { if (e.target === modal) close(); };

            function onDragStart(clientX) {
                isDragging = true;
                startX = clientX;
                track = [{ x: 0, y: 0, t: Date.now() }];
                btn.style.cursor = 'grabbing';
            }

            function onDragMove(clientX) {
                if (!isDragging || !captchaData) return;
                let newX = clientX - startX;
                newX = Math.max(0, Math.min(newX, 250));
                currentX = newX;
                btn.style.left = newX + 'px';
                sliderImg.style.left = newX + 'px';
                progress.style.width = newX + 'px';
                track.push({ x: newX, y: 0, t: Date.now() });
            }

            async function onDragEnd() {
                if (!isDragging) return;
                isDragging = false;
                btn.style.cursor = 'grab';
                if (!captchaData || currentX === 0) return;

                const res = await fetch(API_BASE + '/api/verify', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ token: captchaData.token, x: Math.round(currentX), track })
                });
                const result = await res.json();

                if (result.success) {
                    msg.textContent = '验证成功';
                    msg.className = 'captcha-msg success';
                    setTimeout(() => {
                        close();
                        onSuccess(result.ticket);
                    }, 500);
                } else {
                    msg.textContent = result.message || '验证失败';
                    msg.className = 'captcha-msg error';
                    setTimeout(loadCaptcha, 1000);
                }
            }

            // 鼠标事件
            btn.onmousedown = (e) => onDragStart(e.clientX);
            document.addEventListener('mousemove', (e) => onDragMove(e.clientX));
            document.addEventListener('mouseup', onDragEnd);

            // 触摸事件
            btn.ontouchstart = (e) => { e.preventDefault(); onDragStart(e.touches[0].clientX); };
            document.addEventListener('touchmove', (e) => { if (isDragging) onDragMove(e.touches[0].clientX); });
            document.addEventListener('touchend', onDragEnd);

            loadCaptcha();
        }
    };
})(window);
