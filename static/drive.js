(() => {
  const sidebar = document.querySelector('#sidebar');
  if (sidebar) {
    const desktop = matchMedia('(min-width:1100px)');
    const setMenu = () => {
      if (desktop.matches) sidebar.removeAttribute('popover');
      else sidebar.setAttribute('popover','auto');
    };
    desktop.addEventListener('change', setMenu);
    setMenu();
  }

  const fleet = document.querySelector('#fleet');
  if (fleet) {
    const key = 'driveeasy-fleet-scroll';
    try {
      const previous = JSON.parse(sessionStorage.getItem(key));
      sessionStorage.removeItem(key);
      if (previous && Date.now() - previous.time < 60000) {
        const row = document.getElementById(previous.id);
        const y = row ? row.getBoundingClientRect().top + scrollY - previous.top : previous.y;
        window.scrollTo(0,y);
        fleet.scrollLeft = previous.left;
      }
    } catch {}
    fleet.addEventListener('submit', event => {
      if (event.defaultPrevented) return;
      const form = event.target;
      if (form.method !== 'post') return;
      const plate = form.dataset.plate;
      const question = {
        service: 'Send '+plate+' to maintenance?',
        ready: 'Return '+plate+' to available stock?',
        remove: 'Remove '+plate+' from the fleet? You can restore it later.'
      }[event.submitter?.value];
      if (question && !confirm(question)) {
        event.preventDefault();
        return;
      }
      for (const [name,value] of new URLSearchParams(location.search)) {
        if (!['status','category','search'].includes(name)) continue;
        const hidden = document.createElement('input');
        Object.assign(hidden,{type:'hidden',name,value});
        form.append(hidden);
      }
      const row = form.closest('tr');
      try {
        sessionStorage.setItem(key,JSON.stringify({time:Date.now(),id:row.id,
          top:row.getBoundingClientRect().top,y:scrollY,left:fleet.scrollLeft}));
      } catch {}
    });
  }
  document.querySelectorAll('.account-action, .change-rate').forEach(form => {
    form.addEventListener('submit',event => {
      const question = form.classList.contains('change-rate')
        ? 'Change the daily rate for '+form.dataset.category+' to Rs '+form.elements.daily_rate.value+' for future rentals?'
        : event.submitter.textContent+' '+form.dataset.person+'?';
      if (!confirm(question)) event.preventDefault();
    });
  });
  const booking = document.querySelector('#booking');
  if (booking) {
    const {car_id:car,due_date:due} = booking.elements;
    const estimate = () => {
      const rate = Number(car.selectedOptions[0]?.dataset.rate);
      const days = Math.max(1,(due.valueAsNumber-Date.parse(due.min))/86400000);
      booking.querySelector('output').textContent = rate && due.value && due.validity.valid
        ? 'Estimated bill · '+days+' day(s) × Rs '+rate.toLocaleString('en-US')+' = Rs '+(rate*days).toLocaleString('en-US')
        : 'Choose a car and valid due date for an estimate.';
    };
    booking.addEventListener('input',estimate);
    estimate();
  }
})();
