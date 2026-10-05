% File: generateSignal.m
% Author: Liam Foulger
% Date Created: 2025-11-15
% Last Updated: 2026-10-02
%
% [t,signal] = generateSignal(type,duration,fs,options)
%
% Function to generate variety of signals, depending on use-case
% Outputs:
% - t: time (seconds)
% - signal: signal, normalized to amplitude of ±1

function [t,signal] = generateSignal(type,duration,fs,options)
    arguments
        type (1,1) string {mustBeMember(type, ["sine","MVS","SVS","square","syncMS"])} % what kind of signal
        duration (1,1) double {mustBePositive, mustBeFinite, mustBeReal} % signal duration (seconds)
        fs (1,1) double {mustBePositive, mustBeFinite, mustBeReal} % sample rate (Hz)
        options.sineFreq (1,1) double = NaN % for sine, what frequency?
        options.svsLowCut (1,1) double = 0 % low cutoff frequency for SVS signal - only if creating bandpass signal
        options.svsHighCut (1,1) double = NaN % high cutoff frequency for SVS signal:   
                                                    % for lowpass, this is
                                                    % the cutoff
                                                    % for bandpass, this is
                                                    % the upper frequency
        options.svsFiltOrder (1,1) double = 4 % filter order for SVS signal
        options.svsNumAttemps (1,1) double = 100 % how many SVS signals to generate to find "best" (least cresting)
        options.syncSquareDur (1,1) double = 2 % duration of square pulse at start and end of 'syncMS'
    end
    t = (1/fs):(1/fs):duration;

    switch type
        case "sine"
            if isnan(options.sineFreq)
                error("Must include value for 'sineFreq'!")
            end
            signal = sin(2.*pi.*options.sineFreq.*t);

        case "MVS"
            % TODO!

        case "SVS"
            amp = 1;
            cutoff = 0.1;

            if isnan(options.svsHighCut)
                error("Must include value for 'svsHighCut'!")
            elseif options.svsLowCut <= 0
                [b,a] = butter(options.svsFiltOrder , options.svsHighCut./(fs/2),'low'); % lowpass filter
            elseif options.svsLowCut >= options.svsHighCut
                error("Low cut must be lower than high cut!")
            else
                [b,a] = butter(options.svsFiltOrder , [options.svsLowCut options.svsHighCut]./(fs/2),'bandpass'); % bandpass filter
            end


            svsList = NaN(fs*duration,options.svsNumAttemps);
            for ii = 1:options.svsNumAttemps

                svsList(:,ii) = rand(fs*duration,1)-.5;
                svsList(svsList(:,ii) > cutoff,ii) = cutoff;
                svsList(svsList(:,ii) < -cutoff,ii) = -cutoff;

                svsList(:,ii) = filtfilt(b,a,svsList(:,ii));
                svsList(:,ii) = amp.*(svsList(:,ii)./(max(abs(svsList(:,ii)))));
            end

            svsList(:,abs(svsList(1,:)) > 1.5) = []; % making sure the start of the signal isn't too high (ie a big jump from 0)
            [~,bestIDX] = max(rms(svsList));
            signal = svsList(:,bestIDX);


        case "square"

            signal = ones([duration*fs 1]);

        case "syncMS"

            t_temp = (1/fs):(1/fs):(duration - 2*options.syncSquareDur);

            f_range= [0.01 0.5]; %range of frequencies
            amp_range = [-1 1]; %range of amplitudes (will all be scaled to ±1 anyways)
            phase_range = [0 pi]; %range of phase shift

            % add some randomization, so no two signals are the same
            num = 1000; %number of sine waves combined to make multisine profile

            rand_f = (f_range(2)-f_range(1)).*rand(num,1) + f_range(1);
            rand_amp = (amp_range(2)-amp_range(1)).*rand(num,1) + amp_range(1);
            rand_phase = (phase_range(2)-phase_range(1)).*rand(num,1) + phase_range(1);

            %generating multisine wave
            y = zeros(length(t_temp),1);
            for i = 1:1:num

                a = rand_amp(i)*sin(2*pi*rand_f(i)*t_temp + rand_phase(i))';

                y = y + a;
            end

            %rescale multisine wave so max amplitude is 1
            scale = max(abs(y));
            y = y/scale;

            %add square waves to start and end
            squares = ones(options.syncSquareDur*fs, 1);
            signal = [squares; y; squares]; 

        otherwise
            error("Type not recognized!")

    end




end