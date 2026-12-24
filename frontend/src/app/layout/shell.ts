import { Component, computed, inject, signal } from '@angular/core';
import { NavigationEnd, Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { Title } from '@angular/platform-browser';
import { filter } from 'rxjs';
import { Session } from '../core/session';
import { Icon } from '../shared/icon';
import { CompanionPanel } from './companion/companion';
import { navFor } from './nav';

@Component({
  selector: 'app-shell',
  imports: [RouterOutlet, RouterLink, RouterLinkActive, Icon, CompanionPanel],
  templateUrl: './shell.html',
  styleUrl: './shell.css',
})
export class Shell {
  private router = inject(Router);
  private title = inject(Title);
  readonly session = inject(Session);
  readonly groups = computed(() => navFor(this.session.role()));
  readonly menuOpen = signal(false);
  readonly companionOpen = signal(false);   // narrow screens: the companion is a sheet
  readonly pageTitle = signal('Home');
  readonly pageIcon = signal('auto_stories');

  constructor() {
    void this.session.load();
    this.router.events.pipe(filter(e => e instanceof NavigationEnd)).subscribe(() => {
      this.menuOpen.set(false);
      const url = this.router.url.split(/[?#]/)[0];
      const item = this.groups().flatMap(g => g.items).find(i => (i.path === '/' ? url === '/' : url.startsWith(i.path)));
      this.pageTitle.set(item?.label ?? 'Home');
      this.pageIcon.set(item?.icon ?? 'auto_stories');
      this.title.setTitle(`${item?.label ?? 'Home'} · Assistant`);
    });
  }
}
